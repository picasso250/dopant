; Original x86-64 AVX2 fixed-string & byte scanner for Dopant dgrep.
; Uses Dopant's Win64-style calling convention on both Windows and Linux:
;   args: rcx, rdx, r8, r9   |   return: rax
;   volatile: rax, rcx, rdx, r8, r9, r10, r11, ymm0-ymm5
;   callee-saved: rbx, rbp, rdi, rsi (preserved when used)

section .text

; i64 find_match_avx2(i64 hay, i64 hay_len, i64 needle, i64 needle_len)
find_match_avx2:
    test r9, r9
    jle .zero_ret
    cmp rdx, r9
    jl .not_found_fast

    push rbx
    push rsi
    push rdi

    ; rdi = limit = hay_len - needle_len + 1 (>= 1)
    mov rdi, rdx
    sub rdi, r9
    inc rdi

    ; r10 = last_off = needle_len - 1
    mov r10, r9
    dec r10

    ; rsi = hay + last_off
    mov rsi, rcx
    add rsi, r10

    ; Broadcast first and last bytes of needle
    vpbroadcastb ymm0, [r8]
    vpbroadcastb ymm1, [r8 + r10]

    xor rax, rax

    ; 64-byte unrolled AVX2 loop while pos <= limit - 64
    cmp rdi, 64
    jl .loop32_prep
    mov rbx, rdi
    sub rbx, 64

.loop64:
    cmp rax, rbx
    jg .loop32_prep
    vpcmpeqb ymm2, ymm0, [rcx + rax]
    vpcmpeqb ymm3, ymm1, [rsi + rax]
    vpand ymm2, ymm2, ymm3
    vpcmpeqb ymm4, ymm0, [rcx + rax + 32]
    vpcmpeqb ymm5, ymm1, [rsi + rax + 32]
    vpand ymm4, ymm4, ymm5
    vpor ymm3, ymm2, ymm4
    vpmovmskb edx, ymm3
    test edx, edx
    jnz .hit64
    add rax, 64
    jmp .loop64

.hit64:
    vpmovmskb edx, ymm2
    test edx, edx
    jz .hit64_hi
.bit_lo:
    tzcnt r11d, edx
    cmp r9, 2
    jle .found_add_r11
    push rax
    push rbx
    push rdx
    add rax, r11
    mov rbx, 1
.cmp_lo:
    mov r11, rax
    add r11, rbx
    movzx r11d, byte [rcx + r11]
    movzx edx, byte [r8 + rbx]
    cmp r11d, edx
    jne .miss_lo
    inc rbx
    cmp rbx, r10
    jl .cmp_lo
    add rsp, 24
    jmp .found
.miss_lo:
    pop rdx
    pop rbx
    pop rax
    mov r11d, edx
    dec r11d
    and edx, r11d
    jnz .bit_lo

.hit64_hi:
    add rax, 32
    vpmovmskb edx, ymm4
    test edx, edx
    jz .hit64_resume
.bit_hi:
    tzcnt r11d, edx
    cmp r9, 2
    jle .found_add_r11
    push rax
    push rbx
    push rdx
    add rax, r11
    mov rbx, 1
.cmp_hi:
    mov r11, rax
    add r11, rbx
    movzx r11d, byte [rcx + r11]
    movzx edx, byte [r8 + rbx]
    cmp r11d, edx
    jne .miss_hi
    inc rbx
    cmp rbx, r10
    jl .cmp_hi
    add rsp, 24
    jmp .found
.miss_hi:
    pop rdx
    pop rbx
    pop rax
    mov r11d, edx
    dec r11d
    and edx, r11d
    jnz .bit_hi

.hit64_resume:
    add rax, 32
    jmp .loop64

.loop32_prep:
    cmp rdi, 32
    jl .scalar
    mov rbx, rdi
    sub rbx, 32

.loop32:
    cmp rax, rbx
    jg .scalar
    vpcmpeqb ymm2, ymm0, [rcx + rax]
    vpcmpeqb ymm3, ymm1, [rsi + rax]
    vpand ymm2, ymm2, ymm3
    vpmovmskb edx, ymm2
    test edx, edx
    jnz .hit32
    add rax, 32
    jmp .loop32

.hit32:
    tzcnt r11d, edx
    cmp r9, 2
    jle .found_add_r11
    push rax
    push rbx
    push rdx
    add rax, r11
    mov rbx, 1
.cmp32:
    mov r11, rax
    add r11, rbx
    movzx r11d, byte [rcx + r11]
    movzx edx, byte [r8 + rbx]
    cmp r11d, edx
    jne .miss32
    inc rbx
    cmp rbx, r10
    jl .cmp32
    add rsp, 24
    jmp .found
.miss32:
    pop rdx
    pop rbx
    pop rax
    mov r11d, edx
    dec r11d
    and edx, r11d
    jnz .hit32
    add rax, 32
    jmp .loop32

.scalar:
    cmp rax, rdi
    jge .not_found
    movzx edx, byte [rcx + rax]
    movzx r11d, byte [r8]
    cmp edx, r11d
    jne .scalar_next
    movzx edx, byte [rsi + rax]
    movzx r11d, byte [r8 + r10]
    cmp edx, r11d
    jne .scalar_next
    cmp r9, 2
    jle .found
    mov rbx, 1
.cmp_sc:
    mov r11, rax
    add r11, rbx
    movzx r11d, byte [rcx + r11]
    movzx edx, byte [r8 + rbx]
    cmp r11d, edx
    jne .scalar_next
    inc rbx
    cmp rbx, r10
    jl .cmp_sc
    jmp .found

.scalar_next:
    inc rax
    jmp .scalar

.found_add_r11:
    add rax, r11
.found:
    vzeroupper
    pop rdi
    pop rsi
    pop rbx
    ret

.not_found:
    vzeroupper
    pop rdi
    pop rsi
    pop rbx
.not_found_fast:
    mov rax, -1
    ret

.zero_ret:
    xor rax, rax
    ret


; i64 find_byte_avx2(i64 buf, i64 len, i64 target)
find_byte_avx2:
    test rdx, rdx
    jle .fb_not_found_fast
    movd xmm0, r8d
    vpbroadcastb ymm0, xmm0
    xor rax, rax
    mov r10, rdx
    sub r10, 32
    cmp rdx, 32
    jl .fb_scalar

.fb_loop32:
    cmp rax, r10
    jg .fb_scalar
    vpcmpeqb ymm1, ymm0, [rcx + rax]
    vpmovmskb r9d, ymm1
    test r9d, r9d
    jnz .fb_hit
    add rax, 32
    jmp .fb_loop32

.fb_hit:
    tzcnt r9d, r9d
    add rax, r9
    vzeroupper
    ret

.fb_scalar:
    cmp rax, rdx
    jge .fb_not_found
    movzx r9d, byte [rcx + rax]
    cmp r9d, r8d
    je .fb_found_sc
    inc rax
    jmp .fb_scalar

.fb_found_sc:
    vzeroupper
    ret

.fb_not_found:
    vzeroupper
.fb_not_found_fast:
    mov rax, -1
    ret
