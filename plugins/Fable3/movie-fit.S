# Fable III Patch 2, fullscreen Bink draw. Assemble with GNU as --32.
# Link at 0x1ad3b5d with the two stock symbols as specified in the display patch.
.intel_syntax noprefix
.text
.global fit_movie
fit_movie:
    pushad
    mov esi, [ecx+0x28]        # open Bink handle
    test esi, esi
    jz stock_rect
    mov ebp, [esi]             # native movie width
    mov esi, [esi+4]           # native movie height
    test ebp, ebp
    jle stock_rect
    test esi, esi
    jle stock_rect
    mov edi, [esp+36]          # caller's writable RECT
    sub esp, 8
    push esp
    call get_viewport
    add esp, 4
    pop ebx                    # viewport width
    pop ecx                    # viewport height
    test ebx, ebx
    jle stock_rect
    test ecx, ecx
    jle stock_rect

    mov eax, ebx
    mul esi
    cmp edx, ebp               # 64-bit product, guard quotient overflow
    jae fit_height
    div ebp                    # candidate height at full width
    cmp eax, ecx
    ja fit_height
    test eax, eax
    jnz store_height
    inc eax
store_height:
    sub ecx, eax
    shr ecx, 1
    mov dword ptr [edi], 0
    mov [edi+4], ecx
    mov [edi+8], ebx
    add ecx, eax
    mov [edi+12], ecx
    jmp stock_rect

fit_height:
    mov eax, ecx
    mul ebp
    div esi                    # candidate width at full height
    test eax, eax
    jnz store_width
    inc eax
store_width:
    sub ebx, eax
    shr ebx, 1
    mov [edi], ebx
    mov dword ptr [edi+4], 0
    add ebx, eax
    mov [edi+8], ebx
    mov [edi+12], ecx
stock_rect:
    popad
    jmp set_movie_rect
