; rcx=dst list, rdx=src descriptor, r8=element size (1, 2, 4 or 8),
; r9=1 for view, 0 for list/str. The compiler validates view extent.
; Snapshot length and offset; keep the exact owner descriptor rooted across
; reserve. Reload its data pointer after reserve (also safe when owner=dst).
_extend_u8:
    mov r8, 1
    xor r9d, r9d
    jmp _extend_list
_extend_list:
    push rbp
    mov rbp, rsp
    sub rsp, 96
    mov [rbp-8], rcx
    mov [rbp-16], rdx
    mov [rbp-24], r8
    mov rax, [rdx+8]
    mov [rbp-32], rax
    test rax, rax
    jz _extend_list_done
    xor eax, eax
    test r9, r9
    jz _extend_list_owner_ready
    mov rax, [rdx+16]
    mov rdx, [rdx]
    mov [rbp-16], rdx
_extend_list_owner_ready:
    mov [rbp-40], rax
    mov rax, [rcx+8]
    mov [rbp-48], rax
    add rax, [rbp-32]
    jo _extend_list_fail
    mov [rbp-56], rax
    mov rdx, rax
    call _arr_reserve

    mov rcx, [rbp-8]
    mov r8, [rcx]
    mov rax, [rbp-48]
    imul rax, [rbp-24]
    add r8, rax
    mov r9, [rbp-16]
    mov r9, [r9]
    mov rax, [rbp-40]
    imul rax, [rbp-24]
    add r9, rax
    mov r10, [rbp-32]
    imul r10, [rbp-24]
    ; Source is within the old logical range, destination begins after it.
    ; Thus forward copy is safe even for self-extension.
    cmp r10, 8
    jl _extend_list_tail
_extend_list_words:
    mov rax, [r9]
    mov [r8], rax
    add r9, 8
    add r8, 8
    sub r10, 8
    cmp r10, 8
    jge _extend_list_words
_extend_list_tail:
    test r10, r10
    jz _extend_list_finish
_extend_list_bytes:
    mov al, [r9]
    mov [r8], al
    inc r9
    inc r8
    dec r10
    jnz _extend_list_bytes
_extend_list_finish:
    mov rcx, [rbp-8]
    mov rax, [rbp-56]
    mov [rcx+8], rax
_extend_list_done:
    xor eax, eax
    mov rsp, rbp
    pop rbp
    ret
_extend_list_fail:
    mov ecx, 1
    call _rt_exit
