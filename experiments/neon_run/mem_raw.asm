; Raw memory helpers for zero-copy mmap'd model weights & packed f32 buffers.
; Win64 calling convention on both Windows and Linux: rcx, rdx, r8, r9 -> rax.

section .text

; i64 mem_load_u8(i64 addr)
mem_load_u8:
    movzx rax, byte [rcx]
    ret

; i64 mem_load_i8(i64 addr)
mem_load_i8:
    movzx rax, byte [rcx]
    shl rax, 56
    sar rax, 56
    ret

; i64 mem_load_u16(i64 addr)
mem_load_u16:
    movzx rax, word [rcx]
    ret

; i64 mem_load_u32(i64 addr)
mem_load_u32:
    mov eax, dword [rcx]
    ret

; void mem_store_u32(i64 addr, i64 val)
mem_store_u32:
    mov dword [rcx], edx
    ret

; void mem_store_u8(i64 addr, i64 val)
mem_store_u8:
    mov byte [rcx], dl
    ret

; i64 read_cpu_caps()
read_cpu_caps:
    mov rax, [_dp_cpu_features]
    ret

; void force_cpu_caps(i64 mask)
force_cpu_caps:
    mov [_dp_cpu_features], rcx
    ret

; i64 mem_load_i64(i64 addr)
mem_load_i64:
    mov rax, [rcx]
    ret

; void mem_store_i64(i64 addr, i64 val)
mem_store_i64:
    mov [rcx], rdx
    ret

; i64 spin_wait_ne(i64 addr, i64 old_val)
; Spins on volatile [addr] until its value != old_val, then returns the new value.
spin_wait_ne:
.sw_loop:
    mov rax, [rcx]
    cmp rax, rdx
    je .sw_loop
    ret
