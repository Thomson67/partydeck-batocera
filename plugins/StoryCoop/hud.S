# Ocarina Story Co-op Windows v1.0.5. Build with GNU binutils:
# as --64 hud.S -o hud.o && objcopy -O binary -j .text hud.o hud.bin
# Position independent. The Python installer verifies the executable digest.
.intel_syntax noprefix
.text

# Fixed entry table. Each patched CALL enters with the original stack + 8.
jmp map_start
.balign 8, 0x90
jmp map_end
.balign 8, 0x90
jmp buttons_start
.balign 8, 0x90
jmp buttons_end
.balign 8, 0x90
jmp write_vertex
.balign 8, 0x90
map_scale: .float 1.0
button_scale: .float 1.0

# Emit a Fast3D extra geometry mode command into this frame's overlay list.
# Clear our two reserved bits before selecting the next group. Other mode
# bits, including mirrored culling, pass through. The interpreter consumes
# these markers alongside the draw commands, including interpolated frames.
emit:
    mov rcx, [rsp + 0x60]       # caller's GraphicsContext local
    mov rdx, [rcx + 0x360]      # overlay.p
    mov QWORD PTR [rdx], 0x3afcffff
    mov [rdx + 8], rax
    add QWORD PTR [rcx + 0x360], 16
    ret

map_start:
    mov eax, 0x10000
    call emit
    mov rcx, [rsp + 0x758]     # displaced load of play
    ret
map_end:
    xor eax, eax
    call emit
    mov eax, 2
    ret
buttons_start:
    mov rax, [rsp + 0x88]      # pauseCtx
    cmp WORD PTR [rax + 0x250], 0
    jne original_buttons
    mov eax, 0x20000
    call emit
original_buttons:
    movzx eax, BYTE PTR [rsp + 0x70] # fullUi
    ret
buttons_end:
    xor eax, eax
    call emit
    mov rcx, [rsp + 0x68]      # interfaceCtx
    ret

# GfxSpTri1 has just submitted X, Y and Z. RCX is the vertex buffer, R11
# the index of W. Rectangles, textured meshes, text and markers all pass
# here. Transform X/Y in homogeneous clip space around the HUD corner.
write_vertex:
    movss [rcx + r11*4], xmm2   # displaced W store
    mov rbx, [rdi]              # interpreter->mRsp
    test DWORD PTR [rbx + 0x714], 0x30000
    jz done
    sub rsp, 48
    movups [rsp], xmm0
    movups [rsp + 16], xmm1
    movups [rsp + 32], xmm3
    test DWORD PTR [rbx + 0x714], 0x10000
    jz use_buttons
    movss xmm0, [rip + map_scale]
    mov ebx, 1                  # map is at bottom right
    jmp transform
use_buttons:
    movss xmm0, [rip + button_scale]
    xor ebx, ebx                # buttons are at top right
transform:
    movss xmm1, [rcx + r11*4 - 12]
    subss xmm1, xmm2
    mulss xmm1, xmm0
    addss xmm1, xmm2
    movss [rcx + r11*4 - 12], xmm1
    xor bl, BYTE PTR [rbp - 0x23]  # renderer clip_parameters.invertY
    movaps xmm1, xmm2
    test bl, bl
    jz y_anchor_ready
    xorps xmm1, xmm12           # sign bit mask used by GfxSpTri1
y_anchor_ready:
    movss xmm3, [rcx + r11*4 - 8]
    subss xmm3, xmm1
    mulss xmm3, xmm0
    addss xmm3, xmm1
    movss [rcx + r11*4 - 8], xmm3
    movups xmm3, [rsp + 32]
    movups xmm1, [rsp + 16]
    movups xmm0, [rsp]
    add rsp, 48
done:
    ret
