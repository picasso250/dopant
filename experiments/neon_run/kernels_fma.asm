; AVX2 + FMA3 matrix-vector multiply kernels for neon_run.
; Win64 calling convention on both Windows and Linux: rcx, rdx, r8, r9, [rsp+40].
; All callee-saved GPRs (rbx, rbp, rsi, rdi, r12..r15) and XMM6..XMM10 preserved.

section .text

; void matvec_f32_fma(i64 out_ptr, i64 x_ptr, i64 w_ptr, i64 rows, i64 cols)
;   rcx = out (f32[rows])
;   rdx = x   (f32[cols])
;   r8  = w   (f32[rows * cols], row-major)
;   r9  = rows
;   [rsp + 40] = cols (multiple of 8)
matvec_f32_fma:
    push rbx
    push rsi
    push rdi
    ; Stack: 3 pushes = 24B + 8B ret = 32B -> sub rsp, 128 keeps 16B alignment.
    ; 5th arg at [rsp_entry + 40] -> [rsp + 40 + 24 + 128] = [rsp + 192].
    sub rsp, 128
    vmovups [rsp], xmm6
    vmovups [rsp + 16], xmm7
    vmovups [rsp + 32], xmm8
    vmovups [rsp + 48], xmm9
    vmovups [rsp + 64], xmm10
    mov [rsp + 80], r12
    mov [rsp + 88], r13
    mov [rsp + 96], r14
    mov [rsp + 104], r15

    mov r10, [rsp + 192]    ; r10 = cols
    mov r11, r10
    shl r11, 2              ; r11 = row_bytes = cols * 4
    xor r12, r12            ; r12 = r = 0

    ; Process 4 rows at a time while r + 4 <= rows
    mov r13, r9
    sub r13, 4
.f32_row4:
    cmp r12, r13
    jg .f32_row1_check

    ; Row pointers: rsi=w0, rdi=w1, r14=w2, r15=w3
    mov rsi, r8
    mov rdi, rsi
    add rdi, r11
    mov r14, rdi
    add r14, r11
    mov r15, r14
    add r15, r11

    vxorps ymm6, ymm6, ymm6
    vxorps ymm7, ymm7, ymm7
    vxorps ymm8, ymm8, ymm8
    vxorps ymm9, ymm9, ymm9

    xor rax, rax            ; byte offset along row (0 .. row_bytes)
.f32_row4_k:
    cmp rax, r11
    jge .f32_row4_reduce

    vmovups ymm0, [rdx + rax]
    vmovups ymm1, [rsi + rax]
    vfmadd231ps ymm6, ymm0, ymm1
    vmovups ymm2, [rdi + rax]
    vfmadd231ps ymm7, ymm0, ymm2
    vmovups ymm3, [r14 + rax]
    vfmadd231ps ymm8, ymm0, ymm3
    vmovups ymm4, [r15 + rax]
    vfmadd231ps ymm9, ymm0, ymm4

    add rax, 32
    jmp .f32_row4_k

.f32_row4_reduce:
    ; Horizontal sum of ymm6 -> out[r]
    vextractf128 xmm1, ymm6, 1
    vaddps xmm0, xmm6, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4], eax

    ; ymm7 -> out[r+1]
    vextractf128 xmm1, ymm7, 1
    vaddps xmm0, xmm7, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4 + 4], eax

    ; ymm8 -> out[r+2]
    vextractf128 xmm1, ymm8, 1
    vaddps xmm0, xmm8, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4 + 8], eax

    ; ymm9 -> out[r+3]
    vextractf128 xmm1, ymm9, 1
    vaddps xmm0, xmm9, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4 + 12], eax

    ; Advance w_ptr by 4 * row_bytes
    mov r8, r15
    add r8, r11
    add r12, 4
    jmp .f32_row4

.f32_row1_check:
    cmp r12, r9
    jge .f32_done

    vxorps ymm6, ymm6, ymm6
    xor rax, rax
.f32_row1_k:
    cmp rax, r11
    jge .f32_row1_reduce
    vmovups ymm0, [rdx + rax]
    vmovups ymm1, [r8 + rax]
    vfmadd231ps ymm6, ymm0, ymm1
    add rax, 32
    jmp .f32_row1_k

.f32_row1_reduce:
    vextractf128 xmm1, ymm6, 1
    vaddps xmm0, xmm6, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4], eax

    add r8, r11
    inc r12
    jmp .f32_row1_check

.f32_done:
    mov r12, [rsp + 80]
    mov r13, [rsp + 88]
    mov r14, [rsp + 96]
    mov r15, [rsp + 104]
    vmovups xmm6, [rsp]
    vmovups xmm7, [rsp + 16]
    vmovups xmm8, [rsp + 32]
    vmovups xmm9, [rsp + 48]
    vmovups xmm10, [rsp + 64]
    vzeroupper
    add rsp, 128
    pop rdi
    pop rsi
    pop rbx
    ret


; void matvec_q8_fma(i64 out_ptr, i64 x_ptr, i64 w_ptr, i64 rows, i64 cols)
;   Q8_0 block = 36 bytes: [f32 scale][32 x i8 qs], cols is multiple of 32.
;   Processes 4 rows simultaneously sharing x loads in ymm0..ymm3!
matvec_q8_fma:
    push rbx
    push rsi
    push rdi
    sub rsp, 128
    vmovups [rsp], xmm6
    vmovups [rsp + 16], xmm7
    vmovups [rsp + 32], xmm8
    vmovups [rsp + 48], xmm9
    vmovups [rsp + 64], xmm10
    mov [rsp + 80], r12
    mov [rsp + 88], r13
    mov [rsp + 96], r14
    mov [rsp + 104], r15

    ; r10 = num_blocks = cols / 32
    mov r10, [rsp + 192]
    shr r10, 5
    ; r11 = row_bytes = num_blocks * 36 = num_blocks * 32 + num_blocks * 4
    mov r11, r10
    shl r11, 5
    lea r11, [r11 + r10*4]
    xor r12, r12            ; r12 = r = 0

    mov r13, r9
    sub r13, 4
.q8_row4:
    cmp r12, r13
    jg .q8_row1_check

    mov rsi, r8             ; row 0
    mov rdi, rsi
    add rdi, r11            ; row 1
    mov r14, rdi
    add r14, r11            ; row 2
    mov r15, r14
    add r15, r11            ; row 3

    vxorps ymm6, ymm6, ymm6
    vxorps ymm7, ymm7, ymm7
    vxorps ymm8, ymm8, ymm8
    vxorps ymm9, ymm9, ymm9

    mov rbx, rdx            ; rbx = x cursor
    mov rax, r10            ; rax = remaining blocks
.q8_row4_blk:
    cmp rax, 0
    jle .q8_row4_reduce

    ; Load 32 floats of x into ymm0..ymm3 (reused across all 4 rows!)
    vmovups ymm0, [rbx]
    vmovups ymm1, [rbx + 32]
    vmovups ymm2, [rbx + 64]
    vmovups ymm3, [rbx + 96]

    ; --- Row 0 ---
    vpmovsxbd ymm4, qword [rsi + 4]
    vcvtdq2ps ymm4, ymm4
    vmulps ymm10, ymm4, ymm0
    vpmovsxbd ymm4, qword [rsi + 12]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm1
    vpmovsxbd ymm4, qword [rsi + 20]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm2
    vpmovsxbd ymm4, qword [rsi + 28]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm3
    vbroadcastss ymm5, dword [rsi]
    vfmadd231ps ymm6, ymm10, ymm5

    ; --- Row 1 ---
    vpmovsxbd ymm4, qword [rdi + 4]
    vcvtdq2ps ymm4, ymm4
    vmulps ymm10, ymm4, ymm0
    vpmovsxbd ymm4, qword [rdi + 12]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm1
    vpmovsxbd ymm4, qword [rdi + 20]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm2
    vpmovsxbd ymm4, qword [rdi + 28]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm3
    vbroadcastss ymm5, dword [rdi]
    vfmadd231ps ymm7, ymm10, ymm5

    ; --- Row 2 ---
    vpmovsxbd ymm4, qword [r14 + 4]
    vcvtdq2ps ymm4, ymm4
    vmulps ymm10, ymm4, ymm0
    vpmovsxbd ymm4, qword [r14 + 12]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm1
    vpmovsxbd ymm4, qword [r14 + 20]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm2
    vpmovsxbd ymm4, qword [r14 + 28]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm3
    vbroadcastss ymm5, dword [r14]
    vfmadd231ps ymm8, ymm10, ymm5

    ; --- Row 3 ---
    vpmovsxbd ymm4, qword [r15 + 4]
    vcvtdq2ps ymm4, ymm4
    vmulps ymm10, ymm4, ymm0
    vpmovsxbd ymm4, qword [r15 + 12]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm1
    vpmovsxbd ymm4, qword [r15 + 20]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm2
    vpmovsxbd ymm4, qword [r15 + 28]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm3
    vbroadcastss ymm5, dword [r15]
    vfmadd231ps ymm9, ymm10, ymm5

    add rbx, 128
    add rsi, 36
    add rdi, 36
    add r14, 36
    add r15, 36
    dec rax
    jmp .q8_row4_blk

.q8_row4_reduce:
    vextractf128 xmm1, ymm6, 1
    vaddps xmm0, xmm6, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4], eax

    vextractf128 xmm1, ymm7, 1
    vaddps xmm0, xmm7, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4 + 4], eax

    vextractf128 xmm1, ymm8, 1
    vaddps xmm0, xmm8, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4 + 8], eax

    vextractf128 xmm1, ymm9, 1
    vaddps xmm0, xmm9, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4 + 12], eax

    ; r15 already advanced to end of row 3 = start of row 4!
    mov r8, r15
    add r12, 4
    jmp .q8_row4

.q8_row1_check:
    cmp r12, r9
    jge .q8_done

    mov rsi, r8
    mov rbx, rdx
    vxorps ymm6, ymm6, ymm6
    mov rax, r10
.q8_row1_blk:
    cmp rax, 0
    jle .q8_row1_reduce

    vmovups ymm0, [rbx]
    vmovups ymm1, [rbx + 32]
    vmovups ymm2, [rbx + 64]
    vmovups ymm3, [rbx + 96]

    vpmovsxbd ymm4, qword [rsi + 4]
    vcvtdq2ps ymm4, ymm4
    vmulps ymm10, ymm4, ymm0
    vpmovsxbd ymm4, qword [rsi + 12]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm1
    vpmovsxbd ymm4, qword [rsi + 20]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm2
    vpmovsxbd ymm4, qword [rsi + 28]
    vcvtdq2ps ymm4, ymm4
    vfmadd231ps ymm10, ymm4, ymm3
    vbroadcastss ymm5, dword [rsi]
    vfmadd231ps ymm6, ymm10, ymm5

    add rbx, 128
    add rsi, 36
    dec rax
    jmp .q8_row1_blk

.q8_row1_reduce:
    vextractf128 xmm1, ymm6, 1
    vaddps xmm0, xmm6, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    mov dword [rcx + r12*4], eax

    mov r8, rsi
    inc r12
    jmp .q8_row1_check

.q8_done:
    mov r12, [rsp + 80]
    mov r13, [rsp + 88]
    mov r14, [rsp + 96]
    mov r15, [rsp + 104]
    vmovups xmm6, [rsp]
    vmovups xmm7, [rsp + 16]
    vmovups xmm8, [rsp + 32]
    vmovups xmm9, [rsp + 48]
    vmovups xmm10, [rsp + 64]
    vzeroupper
    add rsp, 128
    pop rdi
    pop rsi
    pop rbx
    ret


; i64 dot_f32_64_fma(i64 a_ptr, i64 b_ptr) -> f32 bits in eax
; Unrolled 64-float dot product using only caller-saved ymm0..ymm4 (zero prologue!).
dot_f32_64_fma:
    vmovups ymm0, [rcx]
    vmulps ymm0, ymm0, [rdx]
    vmovups ymm1, [rcx + 32]
    vfmadd231ps ymm0, ymm1, [rdx + 32]
    vmovups ymm2, [rcx + 64]
    vmulps ymm2, ymm2, [rdx + 64]
    vmovups ymm3, [rcx + 96]
    vfmadd231ps ymm2, ymm3, [rdx + 96]
    vaddps ymm0, ymm0, ymm2
    vmovups ymm1, [rcx + 128]
    vfmadd231ps ymm0, ymm1, [rdx + 128]
    vmovups ymm2, [rcx + 160]
    vfmadd231ps ymm0, ymm2, [rdx + 160]
    vmovups ymm3, [rcx + 192]
    vfmadd231ps ymm0, ymm3, [rdx + 192]
    vmovups ymm4, [rcx + 224]
    vfmadd231ps ymm0, ymm4, [rdx + 224]
    vextractf128 xmm1, ymm0, 1
    vaddps xmm0, xmm0, xmm1
    vhaddps xmm0, xmm0, xmm0
    vhaddps xmm0, xmm0, xmm0
    movd eax, xmm0
    vzeroupper
    ret


; void axpy_f32_64_fma(i64 out_ptr, i64 v_ptr, i64 weight_f32_bits)
; Unrolled out[0..64] += weight * v[0..64] using caller-saved ymm0..ymm5.
axpy_f32_64_fma:
    mov dword [rsp + 8], r8d
    vbroadcastss ymm5, dword [rsp + 8]
    vmovups ymm0, [rcx]
    vmovups ymm1, [rdx]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx], ymm0
    vmovups ymm0, [rcx + 32]
    vmovups ymm1, [rdx + 32]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx + 32], ymm0
    vmovups ymm0, [rcx + 64]
    vmovups ymm1, [rdx + 64]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx + 64], ymm0
    vmovups ymm0, [rcx + 96]
    vmovups ymm1, [rdx + 96]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx + 96], ymm0
    vmovups ymm0, [rcx + 128]
    vmovups ymm1, [rdx + 128]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx + 128], ymm0
    vmovups ymm0, [rcx + 160]
    vmovups ymm1, [rdx + 160]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx + 160], ymm0
    vmovups ymm0, [rcx + 192]
    vmovups ymm1, [rdx + 192]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx + 192], ymm0
    vmovups ymm0, [rcx + 224]
    vmovups ymm1, [rdx + 224]
    vfmadd231ps ymm0, ymm1, ymm5
    vmovups [rcx + 224], ymm0
    vzeroupper
    ret
