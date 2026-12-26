; ── _arr_reserve: ensure dynamic array { data, len, cap } has cap >= needed ──
; rcx = &arr, rdx = needed, r8 = elem_size (1, 2, 4 or 8)
_arr_reserve:
    test rdx, rdx
    jl _arr_reserve_fail_entry
    cmp [rcx+16], rdx
    jge _arr_reserve_ret
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx        ; arr header
    mov [rbp-16], rdx       ; needed
    mov [rbp-24], r8        ; elem_size

    mov rax, [rcx+16]       ; cap
    test rax, rax
    jg _arr_reserve_grow
    mov rax, 2
_arr_reserve_grow:
    cmp rax, [rbp-16]
    jge _arr_reserve_alloc
    add rax, rax
    jo _arr_reserve_clamp
    jmp _arr_reserve_grow
_arr_reserve_clamp:
    mov rax, [rbp-16]
_arr_reserve_alloc:
    mov [rbp-32], rax       ; new cap
    mov rcx, rax
    imul rcx, [rbp-24]      ; new_cap * elem_size
    jo _arr_reserve_fail
    cmp qword [rbp-24], 8
    jl _arr_reserve_alloc_noscan
    call _rt_alloc
    jmp _arr_reserve_alloc_done
_arr_reserve_alloc_noscan:
    call _rt_alloc_noscan
_arr_reserve_alloc_done:

    mov rcx, [rbp-8]
    mov r8, [rcx]           ; old data
    mov r9, rax             ; new data
    mov r10, [rcx+8]        ; old len
    imul r10, [rbp-24]      ; byte count = old_len * elem_size
    test r10, r10
    jz _arr_reserve_swap
_arr_reserve_copy:
    mov dl, [r8]
    mov [r9], dl
    inc r8
    inc r9
    dec r10
    jnz _arr_reserve_copy
_arr_reserve_swap:
    mov [rcx], rax          ; arr.data = new data
    mov rdx, [rbp-32]
    mov [rcx+16], rdx       ; arr.cap = new cap
    mov rsp, rbp
    pop rbp
_arr_reserve_ret:
    ret
_arr_reserve_fail_entry:
    push rbp
    mov rbp, rsp
    sub rsp, 32
_arr_reserve_fail:
    mov ecx, 1
    call _rt_exit

; ── _arr_push: append one element to dynamic array { data, len, cap } ──
; rcx = &arr, rdx = value, r8 = elem_size (1, 2, 4 or 8)
; returns: rax = 0
_arr_push:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx        ; arr header
    mov [rbp-16], rdx       ; value
    mov [rbp-24], r8        ; elem_size

    mov rdx, [rcx+8]        ; len
    inc rdx                 ; needed = len + 1
    jo _arr_reserve_fail
    cmp [rcx+16], rdx
    jge _arr_push_store
    call _arr_reserve

_arr_push_store:
    mov rcx, [rbp-8]
    mov r8, [rcx]           ; data
    mov r9, [rcx+8]         ; len
    mov rdx, [rbp-16]       ; value
    mov r10, [rbp-24]       ; elem_size
    cmp r10, 1
    je _arr_push_u8
    cmp r10, 2
    je _arr_push_u16
    cmp r10, 4
    je _arr_push_u32
    mov [r8+r9*8], rdx
    jmp _arr_push_done
_arr_push_u16:
    mov word [r8+r9*2], dx
    jmp _arr_push_done
_arr_push_u32:
    mov dword [r8+r9*4], edx
    jmp _arr_push_done
_arr_push_u8:
    mov [r8+r9], dl
_arr_push_done:
    inc qword [rcx+8]
    xor eax, eax
    mov rsp, rbp
    pop rbp
    ret

; ── _arr_fill: allocate dynamic array { data, len, cap } filled with count copies of value ──
; rcx = count, rdx = value, r8 = elem_size (1, 2, 4 or 8)
; returns: rax = &arr
_arr_fill:
    push rbp
    mov rbp, rsp
    sub rsp, 80
    test rcx, rcx
    jl _arr_fill_fail
    mov [rbp-8], rcx        ; count
    mov [rbp-16], rdx       ; value (GC root if pointer)
    mov [rbp-24], r8        ; elem_size
    cmp rcx, 1
    jge _arr_fill_cap_ok
    mov rcx, 1
_arr_fill_cap_ok:
    mov [rbp-40], rcx       ; cap = max(count, 1)
    imul rcx, r8            ; cap * elem_size
    jo _arr_fill_fail
    mov [rbp-48], rcx       ; byte_size

    mov rcx, 24
    call _rt_alloc
    mov [rbp-32], rax       ; arr header (GC root)
    mov rcx, [rbp-8]        ; count
    mov [rax+8], rcx        ; len = count
    mov rcx, [rbp-40]       ; cap
    mov [rax+16], rcx       ; cap = max(count, 1)
    mov rcx, [rbp-48]       ; byte_size
    cmp qword [rbp-24], 8
    jl _arr_fill_alloc_noscan
    call _rt_alloc
    jmp _arr_fill_alloc_done
_arr_fill_alloc_noscan:
    call _rt_alloc_noscan
_arr_fill_alloc_done:
    mov rcx, [rbp-32]       ; arr header
    mov [rcx], rax          ; data = buf

    mov r8, rax             ; dst ptr
    mov r9, [rbp-8]         ; remaining count
    test r9, r9
    jz _arr_fill_done
    mov rdx, [rbp-16]       ; value
    test rdx, rdx
    jz _arr_fill_done       ; _rt_alloc already zero-initialized the buffer
    mov r10, [rbp-24]       ; elem_size
    cmp r10, 1
    je _arr_fill_u8
    cmp r10, 2
    je _arr_fill_u16
    cmp r10, 4
    je _arr_fill_u32
_arr_fill_qword:
    mov [r8], rdx
    add r8, 8
    dec r9
    jnz _arr_fill_qword
    jmp _arr_fill_done
_arr_fill_u16:
    mov word [r8], dx
    add r8, 2
    dec r9
    jnz _arr_fill_u16
    jmp _arr_fill_done
_arr_fill_u32:
    mov dword [r8], edx
    add r8, 4
    dec r9
    jnz _arr_fill_u32
    jmp _arr_fill_done
_arr_fill_u8:
    mov [r8], dl
    inc r8
    dec r9
    jnz _arr_fill_u8
_arr_fill_done:
    mov rax, [rbp-32]
    mov rsp, rbp
    pop rbp
    ret
_arr_fill_fail:
    mov ecx, 1
    call _rt_exit

; rcx=list, rdx=element width. Allocate the option before removing
; the element so the source still roots the payload across allocation.
_arr_pop:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx
    mov [rbp-16], rdx
    mov rcx, 16
    call _rt_alloc
    mov rcx, [rbp-8]
    mov rdx, [rcx+8]
    test rdx, rdx
    jz _arr_pop_done
    dec rdx
    mov [rcx+8], rdx
    mov r8, [rcx]
    cmp qword [rbp-16], 1
    je _arr_pop_byte
    cmp qword [rbp-16], 2
    je _arr_pop_word
    cmp qword [rbp-16], 4
    je _arr_pop_dword
    mov r9, [r8+rdx*8]
    mov qword [r8+rdx*8], 0
    jmp _arr_pop_some
_arr_pop_word:
    movzx r9d, word [r8+rdx*2]
    mov word [r8+rdx*2], 0
    jmp _arr_pop_some
_arr_pop_dword:
    mov r9d, dword [r8+rdx*4]
    mov dword [r8+rdx*4], 0
    jmp _arr_pop_some
_arr_pop_byte:
    movzx r9, byte [r8+rdx]
    mov byte [r8+rdx], 0
_arr_pop_some:
    mov qword [rax], 1
    mov [rax+8], r9
_arr_pop_done:
    mov rsp, rbp
    pop rbp
    ret

; rcx=list, rdx=new len, r8=element width; caller checked 0 <= n <= old len.
; Clear the discarded slots to release GC references, keep capacity.
_arr_truncate:
    mov r9, [rcx+8]
    sub r9, rdx
    mov [rcx+8], rdx
    imul r9, r8
    test r9, r9
    jz _arr_truncate_done
    imul rdx, r8
    add rdx, [rcx]
_arr_truncate_clear:
    mov byte [rdx], 0
    inc rdx
    dec r9
    jnz _arr_truncate_clear
_arr_truncate_done:
    xor eax, eax
    ret
