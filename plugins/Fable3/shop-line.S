# Fable III Patch 2. Register a read-only Talk method alongside
# GetNumLinesInGroup, using its entity/string/bool -> integer binding.
# Assemble with as --32 and link .text at 0x912a43.
.intel_syntax noprefix
.text
.global read_half, register_shop
send_method:
    call register_args           # return address is the member method
read_half:
    xor eax,eax
    cmp DWORD PTR [ecx+0x34],0     # local playback request
    je done
    mov eax,[ecx+0x10]             # resolved line passed to the audio engine
    cmp BYTE PTR [esp+8],0
    je low_half
    shr eax,16
    ret 8
low_half:
    movzx eax,ax                  # LuaPlus numbers have 24 bits of precision
done:
    ret 8
send_name:
    call construct_name          # return address is the method name
name:
    .asciz "PartyDeckLineHalf"
.org 0x16ad2a8 - 0x912a43
register_shop:
    push ebp
    mov ebp,esp
    push eax                      # stack-local LHString
    push -1
    jmp send_name
construct_name:
    lea ecx,[ebp-4]
    call 0x1a01cc0
    push 0                        # member adjustment
    jmp send_method
register_args:
    push eax
    push DWORD PTR [ebp+12]       # stock Talk scope
    push DWORD PTR [ebp+8]        # stock registry
    call 0x7e1d60
    add esp,20
    lea ecx,[ebp-4]
    call 0x1a01320
    leave
    jmp 0x7e1d60                  # preserve the original registration
