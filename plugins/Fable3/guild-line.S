# Patch 2. Add a read-only query to the GuildMessageManager Lua table.
# Assemble with as --32 and link .text at 0x1ad4160. All addresses below
# are PC-relative at runtime, including the closure and its field name.
.intel_syntax noprefix
.text
.global guild_register
guild_register:
    call anchor
anchor:
    pop ebx
    mov eax, [esi+0x1c]          # Lua stack top, after the stock field setter
    mov [eax], edi               # manager passed to the stock registrations
    mov DWORD PTR [eax+4], 2     # LUA_TLIGHTUSERDATA, held by this closure
    add DWORD PTR [esi+0x1c], 8
    push 1
    lea eax, [ebx + read_line - anchor]
    push eax
    push esi
    call 0x5fd310                # lua_pushcclosure(L, read_line, 1)
    add esp, 12
    lea ebx, [ebx + field_name - anchor]
    push ebx
    push esi
    lea ecx, [esp+0x14]          # stock registration context
    call 0x67c540                # register the hashed field for LuaPlus
    push ebx
    push -2
    push esi
    call 0x4076d0                # lua_setfield(L, -2, field_name)
    add esp, 12
    sub DWORD PTR [esi+0x1c], 8  # original table pop
    pop ebx
    jmp 0xbd5083

read_line:
    mov edx, [esp+4]             # lua_State*
    mov eax, [edx+0x20]
    mov eax, [eax-8]             # active C closure
    mov ecx, [eax+0xc]           # manager in upvalue 1
    mov eax, [ecx+8]             # text tag of the current Guild message
    movzx ecx, ax
    shr eax, 16                  # LuaPlus numbers are single precision
    cvtsi2ss xmm0, eax
    cvtsi2ss xmm1, ecx
    mov eax, [edx+0x1c]
    movss [eax], xmm0
    mov DWORD PTR [eax+4], 3
    movss [eax+8], xmm1
    mov DWORD PTR [eax+12], 3
    add DWORD PTR [edx+0x1c], 16
    mov eax, 2
    ret
field_name:
    .asciz "PartyDeckLine"
