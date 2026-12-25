; Tiny target-neutral raw memory helpers for zero-copy mmap'd buffers.
; Win64 calling convention on both Windows and Linux: rcx, rdx, r8, r9 -> rax.

section .text

; i64 mem_load_u8(i64 base, i64 offset)
mem_load_u8:
    movzx rax, byte [rcx + rdx]
    ret

; void mem_copy_raw(i64 dst, i64 src, i64 len)
mem_copy_raw:
    xor rax, rax
    mov r9, r8
    sub r9, 8
    cmp r8, 8
    jl .mc_byte
.mc_qword:
    cmp rax, r9
    jg .mc_byte
    mov r10, [rdx + rax]
    mov [rcx + rax], r10
    add rax, 8
    jmp .mc_qword
.mc_byte:
    cmp rax, r8
    jge .mc_done
    movzx r10d, byte [rdx + rax]
    mov byte [rcx + rax], r10b
    inc rax
    jmp .mc_byte
.mc_done:
    ret

; i64 rfind_byte_raw(i64 buf, i64 start_pos, i64 target)
; Scans backwards from start_pos - 1 down to 0; returns offset or -1.
rfind_byte_raw:
    mov rax, rdx
.rf_loop:
    dec rax
    jl .rf_none
    movzx r9d, byte [rcx + rax]
    cmp r9d, r8d
    je .rf_done
    jmp .rf_loop
.rf_none:
    mov rax, -1
.rf_done:
    ret

; void force_cpu_caps(i64 mask)
force_cpu_caps:
    mov [_dp_cpu_features], rcx
    ret
