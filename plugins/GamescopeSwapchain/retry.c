/* Vulkan layer for the nested Gamescope compositor. Build with:
 * cc -O2 -Wall -Wextra -Werror -fPIC -shared -fvisibility=hidden -pthread \
 *    -I Vulkan-Headers/include retry.c -o libpartydeck-swapchain-retry.so
 */
#define _POSIX_C_SOURCE 200809L
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <vulkan/vk_layer.h>

struct instance_dispatch {
    void *key;
    VkInstance instance;
    PFN_vkGetInstanceProcAddr get_proc;
    PFN_GetPhysicalDeviceProcAddr get_physical_proc;
    struct instance_dispatch *next;
};

struct device_dispatch {
    void *key;
    PFN_vkGetDeviceProcAddr get_proc;
    struct device_dispatch *next;
};

static pthread_mutex_t dispatch_lock = PTHREAD_MUTEX_INITIALIZER;
static struct instance_dispatch *instances;
static struct device_dispatch *devices;

/* Vulkan loader dispatchable objects start with their dispatch table pointer. */
static void *dispatch_key(const void *handle)
{
    void *key = NULL;
    if (handle)
        memcpy(&key, handle, sizeof(key));
    return key;
}

static struct instance_dispatch *instance_for(const void *handle, int remove)
{
    void *key = dispatch_key(handle);
    pthread_mutex_lock(&dispatch_lock);
    struct instance_dispatch **slot = &instances;
    while (*slot && (*slot)->key != key)
        slot = &(*slot)->next;
    struct instance_dispatch *entry = *slot;
    if (entry && remove)
        *slot = entry->next;
    pthread_mutex_unlock(&dispatch_lock);
    return entry;
}

static struct device_dispatch *device_for(VkDevice device, int remove)
{
    void *key = dispatch_key(device);
    pthread_mutex_lock(&dispatch_lock);
    struct device_dispatch **slot = &devices;
    while (*slot && (*slot)->key != key)
        slot = &(*slot)->next;
    struct device_dispatch *entry = *slot;
    if (entry && remove)
        *slot = entry->next;
    pthread_mutex_unlock(&dispatch_lock);
    return entry;
}

static VKAPI_ATTR VkResult VKAPI_CALL create_instance(
    const VkInstanceCreateInfo *info, const VkAllocationCallbacks *allocator, VkInstance *instance)
{
    const VkBaseInStructure *header = info->pNext;
    while (header) {
        if (header->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO &&
                ((const VkLayerInstanceCreateInfo *)header)->function == VK_LAYER_LINK_INFO)
            break;
        header = header->pNext;
    }
    if (!header)
        return VK_ERROR_INITIALIZATION_FAILED;
    VkLayerInstanceCreateInfo *chain = (VkLayerInstanceCreateInfo *)header;
    VkLayerInstanceLink *link = chain->u.pLayerInfo;
    struct instance_dispatch *entry = calloc(1, sizeof(*entry));
    if (!entry)
        return VK_ERROR_OUT_OF_HOST_MEMORY;
    entry->get_proc = link->pfnNextGetInstanceProcAddr;
    entry->get_physical_proc = link->pfnNextGetPhysicalDeviceProcAddr;
    PFN_vkCreateInstance create = (PFN_vkCreateInstance)entry->get_proc(NULL, "vkCreateInstance");
    chain->u.pLayerInfo = link->pNext;
    VkResult result = create(info, allocator, instance);
    if (result != VK_SUCCESS) {
        free(entry);
        return result;
    }
    entry->key = dispatch_key(*instance);
    entry->instance = *instance;
    pthread_mutex_lock(&dispatch_lock);
    entry->next = instances;
    instances = entry;
    pthread_mutex_unlock(&dispatch_lock);
    fprintf(stderr, "[PartyDeck Vulkan] swapchain retry enabled\n");
    return result;
}

static VKAPI_ATTR void VKAPI_CALL destroy_instance(VkInstance instance, const VkAllocationCallbacks *allocator)
{
    struct instance_dispatch *entry = instance_for(instance, 1);
    PFN_vkDestroyInstance destroy = (PFN_vkDestroyInstance)entry->get_proc(instance, "vkDestroyInstance");
    destroy(instance, allocator);
    free(entry);
}

static VKAPI_ATTR VkResult VKAPI_CALL create_device(VkPhysicalDevice physical,
    const VkDeviceCreateInfo *info, const VkAllocationCallbacks *allocator, VkDevice *device)
{
    const VkBaseInStructure *header = info->pNext;
    while (header) {
        if (header->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO &&
                ((const VkLayerDeviceCreateInfo *)header)->function == VK_LAYER_LINK_INFO)
            break;
        header = header->pNext;
    }
    if (!header)
        return VK_ERROR_INITIALIZATION_FAILED;
    VkLayerDeviceCreateInfo *chain = (VkLayerDeviceCreateInfo *)header;
    VkLayerDeviceLink *link = chain->u.pLayerInfo;
    struct device_dispatch *entry = calloc(1, sizeof(*entry));
    if (!entry)
        return VK_ERROR_OUT_OF_HOST_MEMORY;
    entry->get_proc = link->pfnNextGetDeviceProcAddr;
    struct instance_dispatch *parent = instance_for(physical, 0);
    PFN_vkCreateDevice create = parent ? (PFN_vkCreateDevice)link->pfnNextGetInstanceProcAddr(
        parent->instance, "vkCreateDevice") : NULL;
    if (!create) {
        free(entry);
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    chain->u.pLayerInfo = link->pNext;
    VkResult result = create(physical, info, allocator, device);
    if (result != VK_SUCCESS) {
        free(entry);
        return result;
    }
    entry->key = dispatch_key(*device);
    pthread_mutex_lock(&dispatch_lock);
    entry->next = devices;
    devices = entry;
    pthread_mutex_unlock(&dispatch_lock);
    return result;
}

static VKAPI_ATTR void VKAPI_CALL destroy_device(VkDevice device, const VkAllocationCallbacks *allocator)
{
    struct device_dispatch *entry = device_for(device, 1);
    PFN_vkDestroyDevice destroy = (PFN_vkDestroyDevice)entry->get_proc(device, "vkDestroyDevice");
    destroy(device, allocator);
    free(entry);
}

static int retryable(VkResult result)
{
    return result == VK_ERROR_INITIALIZATION_FAILED || result == VK_ERROR_NATIVE_WINDOW_IN_USE_KHR ||
           result == VK_ERROR_OUT_OF_DATE_KHR;
}

static VKAPI_ATTR VkResult VKAPI_CALL create_swapchain(VkDevice device,
    const VkSwapchainCreateInfoKHR *info, const VkAllocationCallbacks *allocator, VkSwapchainKHR *swapchain)
{
    struct device_dispatch *entry = device_for(device, 0);
    PFN_vkCreateSwapchainKHR create = (PFN_vkCreateSwapchainKHR)entry->get_proc(device, "vkCreateSwapchainKHR");
    VkResult result = create(device, info, allocator, swapchain);
    if (result == VK_SUCCESS)
        return result;

    const long delays_ms[] = {16, 32, 64, 128};
    fprintf(stderr, "[PartyDeck Vulkan] vkCreateSwapchainKHR result=%d extent=%ux%u images=%u\n",
            result, info->imageExtent.width, info->imageExtent.height, info->minImageCount);
    /* A failed request can retire oldSwapchain. Only retry without it. */
    for (size_t i = 0; info->oldSwapchain == VK_NULL_HANDLE && retryable(result) &&
            i < sizeof(delays_ms) / sizeof(delays_ms[0]); ++i) {
        const struct timespec delay = {0, delays_ms[i] * 1000000};
        nanosleep(&delay, NULL);
        result = create(device, info, allocator, swapchain);
        fprintf(stderr, "[PartyDeck Vulkan] swapchain retry %zu result=%d\n", i + 1, result);
    }
    return result;
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL get_device_proc(VkDevice device, const char *name)
{
    if (!strcmp(name, "vkGetDeviceProcAddr"))
        return (PFN_vkVoidFunction)get_device_proc;
    struct device_dispatch *entry = device_for(device, 0);
    if (!entry)
        return NULL;
    if (!strcmp(name, "vkDestroyDevice"))
        return (PFN_vkVoidFunction)destroy_device;
    PFN_vkVoidFunction proc = entry->get_proc(device, name);
    if (proc && !strcmp(name, "vkCreateSwapchainKHR"))
        return (PFN_vkVoidFunction)create_swapchain;
    return proc;
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL get_instance_proc(VkInstance instance, const char *name)
{
    if (!strcmp(name, "vkGetInstanceProcAddr"))
        return (PFN_vkVoidFunction)get_instance_proc;
    if (!strcmp(name, "vkCreateInstance"))
        return (PFN_vkVoidFunction)create_instance;
    struct instance_dispatch *entry = instance_for(instance, 0);
    if (!entry)
        return NULL;
    if (!strcmp(name, "vkDestroyInstance"))
        return (PFN_vkVoidFunction)destroy_instance;
    if (!strcmp(name, "vkCreateDevice"))
        return (PFN_vkVoidFunction)create_device;
    if (!strcmp(name, "vkGetDeviceProcAddr"))
        return (PFN_vkVoidFunction)get_device_proc;
    if (!strcmp(name, "vkDestroyDevice"))
        return (PFN_vkVoidFunction)destroy_device;
    PFN_vkVoidFunction proc = entry->get_proc(instance, name);
    if (proc && !strcmp(name, "vkCreateSwapchainKHR"))
        return (PFN_vkVoidFunction)create_swapchain;
    return proc;
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL get_physical_proc(VkInstance instance, const char *name)
{
    struct instance_dispatch *entry = instance_for(instance, 0);
    return entry && entry->get_physical_proc ? entry->get_physical_proc(instance, name) : NULL;
}

__attribute__((visibility("default"))) VKAPI_ATTR VkResult VKAPI_CALL
vkNegotiateLoaderLayerInterfaceVersion(VkNegotiateLayerInterface *interface)
{
    if (interface->loaderLayerInterfaceVersion < 2)
        return VK_ERROR_INITIALIZATION_FAILED;
    interface->loaderLayerInterfaceVersion = 2;
    interface->pfnGetInstanceProcAddr = get_instance_proc;
    interface->pfnGetDeviceProcAddr = get_device_proc;
    interface->pfnGetPhysicalDeviceProcAddr = get_physical_proc;
    return VK_SUCCESS;
}
