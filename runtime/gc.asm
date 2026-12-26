; ── Portable single-threaded conservative non-moving mark-and-sweep GC ──
; OS layer (windows_os.asm / linux_os.asm) provides 5 raw primitives:
;   _os_raw_try_alloc(rcx=size) -> rax=zeroed ptr or 0
;   _os_raw_free(rcx=ptr)
;   _os_arena_reserve(rcx=size) -> rax=base ptr or 0
;   _os_arena_commit(rcx=addr, rdx=size) -> rax=addr or 0
;   _os_arena_decommit(rcx=addr, rdx=size) -> rax=1 on success, 0 on failure
; Managed payloads have no headers. Metadata side tables are raw (unscanned).
; Small objects (<= 256 bytes) use 8 slab size classes in 64 KiB pages.
; Large objects (> 256 bytes) use raw OS alloc + exact-base hash lookup.

section .data
_gc_stack_high:
    dq 0
_gc_objects:
    dq 0
_gc_sizes:
    dq 0
_gc_object_count:
    dq 0
_gc_object_capacity:
    dq 0
_gc_live_bytes:
    dq 0
_gc_small_live_bytes:
    dq 0
_gc_small_object_count:
    dq 0
_gc_threshold:
    dq 8388608
_gc_auto_enabled:
    dq 1
_gc_collections:
    dq 0
_gc_trim_requested:
    dq 0
_gc_low_addr:
    dq 0x7fffffffffffffff
_gc_high_addr:
    dq 0
_gc_table:
    dq 0
_gc_table_capacity:
    dq 0
_gc_marks:
    dq 0
_gc_work:
    dq 0
_gc_work_count:
    dq 0
_gc_small_arena:
    dq 0
_gc_small_arena_end:
    dq 0
_gc_small_page_classes:
    dq 0
_gc_small_page_bumps:
    dq 0
_gc_small_page_free_heads:
    dq 0
_gc_small_page_alloc_maps:
    dq 0
_gc_small_page_mark_maps:
    dq 0
_gc_small_available_heads:
    dq 0
_gc_small_page_next:
    dq 0
_gc_small_page_count:
    dq 0
_gc_class_sizes:
    dq 8, 16, 24, 32, 48, 64, 128, 256
_gc_class_slots:
    dq 8192, 4096, 2730, 2048, 1365, 1024, 512, 256
_gc_class_recip:
    dq 524288, 262144, 174763, 131072, 87382, 65536, 32768, 16384

section .text

; Raw allocation that terminates on OOM. rcx=size, rax=address.
_gc_raw_alloc:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    call _os_raw_try_alloc
    test rax, rax
    jnz _gc_raw_alloc_done
    mov ecx, 1
    call _rt_exit
_gc_raw_alloc_done:
    mov rsp, rbp
    pop rbp
    ret

; Initialize GC: reserve 1 GiB small-object slab arena and allocate metadata tables.
_gc_init:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov rcx, 1073741824
    call _os_arena_reserve
    test rax, rax
    jnz _gc_init_tables
    mov ecx, 1
    call _rt_exit
_gc_init_tables:
    mov [_gc_small_arena], rax
    add rax, 1073741824
    mov [_gc_small_arena_end], rax
    mov rcx, 16384
    call _gc_raw_alloc
    mov [_gc_small_page_classes], rax
    mov rcx, 131072
    call _gc_raw_alloc
    mov [_gc_small_page_bumps], rax
    mov rcx, 131072
    call _gc_raw_alloc
    mov [_gc_small_page_free_heads], rax
    mov rcx, 131072
    call _gc_raw_alloc
    mov [_gc_small_page_alloc_maps], rax
    mov rcx, 131072
    call _gc_raw_alloc
    mov [_gc_small_page_mark_maps], rax
    mov rcx, 64
    call _gc_raw_alloc
    mov [_gc_small_available_heads], rax
    mov rcx, 131072
    call _gc_raw_alloc
    mov [_gc_small_page_next], rax
    mov rsp, rbp
    pop rbp
    ret

; Map requested size rcx (<= 256) to class id rax in 1..8.
_gc_size_to_class:
    cmp rcx, 8
    jle _gc_cls_1
    cmp rcx, 16
    jle _gc_cls_2
    cmp rcx, 24
    jle _gc_cls_3
    cmp rcx, 32
    jle _gc_cls_4
    cmp rcx, 48
    jle _gc_cls_5
    cmp rcx, 64
    jle _gc_cls_6
    cmp rcx, 128
    jle _gc_cls_7
    mov rax, 8
    ret
_gc_cls_1:
    mov rax, 1
    ret
_gc_cls_2:
    mov rax, 2
    ret
_gc_cls_3:
    mov rax, 3
    ret
_gc_cls_4:
    mov rax, 4
    ret
_gc_cls_5:
    mov rax, 5
    ret
_gc_cls_6:
    mov rax, 6
    ret
_gc_cls_7:
    mov rax, 7
    ret

; Commit one 64 KiB page for class rcx (1..8). Returns page index + 1.
_gc_small_acquire_page:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx
    mov rax, [_gc_small_page_count]
    cmp rax, 16384
    jl _gc_small_acquire_commit
    mov ecx, 1
    call _rt_exit
_gc_small_acquire_commit:
    mov [rbp-16], rax
    imul rax, 65536
    add rax, [_gc_small_arena]
    mov rcx, rax
    mov rdx, 65536
    call _os_arena_commit
    test rax, rax
    jnz _gc_small_acquire_maps
    mov ecx, 1
    call _rt_exit
_gc_small_acquire_maps:
    mov rcx, [rbp-8]
    dec rcx
    lea r8, [_gc_class_slots]
    mov rax, [r8+rcx*8]
    mov [rbp-32], rax
    mov rcx, rax
    call _gc_raw_alloc
    mov [rbp-40], rax
    mov rcx, [rbp-32]
    call _gc_raw_alloc
    mov [rbp-48], rax
    mov rax, [rbp-16]
    mov r8, [_gc_small_page_classes]
    mov rcx, [rbp-8]
    mov byte [r8+rax], cl
    mov r8, [_gc_small_page_alloc_maps]
    mov r9, [rbp-40]
    mov [r8+rax*8], r9
    mov r8, [_gc_small_page_mark_maps]
    mov r9, [rbp-48]
    mov [r8+rax*8], r9
    mov r8, [_gc_small_page_next]
    mov r9, [_gc_small_available_heads]
    mov rcx, [rbp-8]
    dec rcx
    mov r10, [r9+rcx*8]
    mov [r8+rax*8], r10
    inc rax
    mov [_gc_small_page_count], rax
    mov [r9+rcx*8], rax
    mov rsp, rbp
    pop rbp
    ret

; Allocate a zeroed small slot (8..256B). rcx=requested size, rdx=noscan (0 or 1).
_gc_small_alloc:
    push rbp
    mov rbp, rsp
    sub rsp, 80
    mov [rbp-56], rdx               ; noscan flag
    call _gc_size_to_class
    mov [rbp-8], rax                ; class id (1..8)
    dec rax
    lea r8, [_gc_class_sizes]
    mov rcx, [r8+rax*8]
    mov [rbp-40], rcx               ; slot size in bytes
    lea r8, [_gc_class_slots]
    mov rcx, [r8+rax*8]
    mov [rbp-48], rcx               ; slots per page
_gc_small_alloc_select:
    mov r8, [_gc_small_available_heads]
    mov rcx, [rbp-8]
    dec rcx
    mov rax, [r8+rcx*8]
    test rax, rax
    jnz _gc_small_alloc_page_ready
    mov rcx, [rbp-8]
    call _gc_small_acquire_page
_gc_small_alloc_page_ready:
    dec rax
    mov [rbp-16], rax               ; page index
    mov r8, [_gc_small_page_bumps]
    cmp qword [r8+rax*8], -1       ; explicitly decommitted empty page
    jne _gc_small_alloc_committed
    imul rax, 65536
    add rax, [_gc_small_arena]
    mov rcx, rax
    mov rdx, 65536
    call _os_arena_commit
    test rax, rax
    jnz _gc_small_alloc_recommitted
    mov ecx, 1
    call _rt_exit
_gc_small_alloc_recommitted:
    mov rax, [rbp-16]
    mov r8, [_gc_small_page_bumps]
    mov qword [r8+rax*8], 0
_gc_small_alloc_committed:
    mov r8, [_gc_small_page_free_heads]
    mov r9, [r8+rax*8]
    test r9, r9
    jz _gc_small_alloc_bump
    dec r9
    mov [rbp-24], r9                ; slot index
    mov r10, rax
    imul r10, 65536
    mov r11, r9
    imul r11, [rbp-40]
    add r10, r11
    add r10, [_gc_small_arena]
    mov r11, [r10]
    mov [r8+rax*8], r11
    jmp _gc_small_alloc_record
_gc_small_alloc_bump:
    mov r8, [_gc_small_page_bumps]
    mov r9, [r8+rax*8]
    mov [rbp-24], r9
    cmp r9, [rbp-48]
    jl _gc_small_alloc_use_bump
    mov r8, [_gc_small_available_heads]
    mov rcx, [rbp-8]
    dec rcx
    mov r9, [_gc_small_page_next]
    mov r10, [rbp-16]
    mov r11, [r9+r10*8]
    mov [r8+rcx*8], r11
    mov qword [r9+r10*8], 0
    jmp _gc_small_alloc_select
_gc_small_alloc_use_bump:
    mov rax, [rbp-16]
    inc qword [r8+rax*8]
    mov r10, rax
    imul r10, 65536
    mov r11, r9
    imul r11, [rbp-40]
    add r10, r11
    add r10, [_gc_small_arena]
_gc_small_alloc_record:
    mov [rbp-32], r10
    mov rax, [rbp-16]
    mov r8, [_gc_small_page_alloc_maps]
    mov r8, [r8+rax*8]
    mov r9, [rbp-24]
    mov dl, 1
    cmp qword [rbp-56], 0
    je _gc_small_alloc_flag_ready
    mov dl, 2
_gc_small_alloc_flag_ready:
    mov byte [r8+r9], dl
    ; Zero the slot (slot size is multiple of 8 bytes)
    xor edx, edx
    mov rcx, [rbp-40]
_gc_small_zero_loop:
    cmp rdx, rcx
    jge _gc_small_zeroed
    mov qword [r10+rdx], 0
    add rdx, 8
    jmp _gc_small_zero_loop
_gc_small_zeroed:
    inc qword [_gc_small_object_count]
    mov rax, [rbp-40]
    add [_gc_small_live_bytes], rax
    add [_gc_live_bytes], rax
    mov rax, [rbp-32]
    mov rsp, rbp
    pop rbp
    ret

; Grow persistent parallel large-object address/size tables. rcx=new capacity.
_gc_grow_objects:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx
    imul rcx, 8
    call _gc_raw_alloc
    mov [rbp-16], rax
    mov rcx, [rbp-8]
    imul rcx, 8
    call _gc_raw_alloc
    mov [rbp-24], rax
    mov qword [rbp-32], 0
_gc_grow_copy:
    mov rax, [rbp-32]
    cmp rax, [_gc_object_count]
    jge _gc_grow_copied
    mov r8, [_gc_objects]
    mov r9, [r8+rax*8]
    mov r10, [rbp-16]
    mov [r10+rax*8], r9
    mov r8, [_gc_sizes]
    mov r9, [r8+rax*8]
    mov r10, [rbp-24]
    mov [r10+rax*8], r9
    inc qword [rbp-32]
    jmp _gc_grow_copy
_gc_grow_copied:
    mov rcx, [_gc_objects]
    call _os_raw_free
    mov rcx, [_gc_sizes]
    call _os_raw_free
    mov rax, [rbp-16]
    mov [_gc_objects], rax
    mov rax, [rbp-24]
    mov [_gc_sizes], rax
    mov rax, [rbp-8]
    mov [_gc_object_capacity], rax
    mov rsp, rbp
    pop rbp
    ret

_gc_ensure_object_capacity:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov rax, [_gc_object_count]
    cmp rax, [_gc_object_capacity]
    jl _gc_ensure_done
    mov rcx, [_gc_object_capacity]
    test rcx, rcx
    jnz _gc_ensure_double
    mov rcx, 1024
    jmp _gc_ensure_grow
_gc_ensure_double:
    add rcx, rcx
_gc_ensure_grow:
    call _gc_grow_objects
_gc_ensure_done:
    mov rsp, rbp
    pop rbp
    ret

; Insert address rcx -> object index rdx into the temporary hash table.
_gc_table_insert:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov [rbp-8], rcx
    mov [rbp-16], rdx
    mov rax, rcx
    mov cl, 4
    shr rax, cl
    mov r8, [_gc_table_capacity]
    dec r8
    and rax, r8
_gc_table_insert_probe:
    mov r9, [_gc_table]
    cmp qword [r9+rax*8], 0
    je _gc_table_insert_store
    inc rax
    and rax, r8
    jmp _gc_table_insert_probe
_gc_table_insert_store:
    mov rdx, [rbp-16]
    inc rdx
    mov [r9+rax*8], rdx
    mov rsp, rbp
    pop rbp
    ret

; Exact-base large-object lookup (unsigned bounds). rcx=candidate, rax=index or -1.
_gc_lookup:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov [rbp-8], rcx
    test rcx, rcx
    jz _gc_lookup_miss
    mov r8, [_gc_low_addr]
    cmp rcx, r8
    jb _gc_lookup_miss
    mov r8, [_gc_high_addr]
    cmp rcx, r8
    ja _gc_lookup_miss
    mov rax, rcx
    mov cl, 4
    shr rax, cl
    mov r8, [_gc_table_capacity]
    dec r8
    and rax, r8
_gc_lookup_probe:
    mov r9, [_gc_table]
    mov r10, [r9+rax*8]
    test r10, r10
    jz _gc_lookup_miss
    dec r10
    mov r9, [_gc_objects]
    mov r9, [r9+r10*8]
    cmp r9, [rbp-8]
    je _gc_lookup_hit
    inc rax
    and rax, r8
    jmp _gc_lookup_probe
_gc_lookup_hit:
    mov rax, r10
    mov rsp, rbp
    pop rbp
    ret
_gc_lookup_miss:
    mov rax, -1
    mov rsp, rbp
    pop rbp
    ret

; Allocate temporary hash table, mark bytes, and DFS work stack.
_gc_prepare_collection:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov rax, [_gc_object_count]
    add rax, rax
    mov [rbp-8], rax
    mov qword [rbp-16], 1
_gc_prepare_cap_loop:
    mov rax, [rbp-16]
    cmp rax, [rbp-8]
    jge _gc_prepare_cap_done
    add rax, rax
    mov [rbp-16], rax
    jmp _gc_prepare_cap_loop
_gc_prepare_cap_done:
    mov rax, [rbp-16]
    mov [_gc_table_capacity], rax
    imul rax, 8
    mov rcx, rax
    call _gc_raw_alloc
    mov [_gc_table], rax
    mov rcx, [_gc_object_count]
    test rcx, rcx
    jnz _gc_prepare_marks_size
    mov rcx, 1
_gc_prepare_marks_size:
    call _gc_raw_alloc
    mov [_gc_marks], rax
    mov rcx, [_gc_object_count]
    add rcx, [_gc_small_object_count]
    test rcx, rcx
    jnz _gc_prepare_work_size
    mov rcx, 1
_gc_prepare_work_size:
    imul rcx, 8
    call _gc_raw_alloc
    mov [_gc_work], rax
    mov qword [_gc_work_count], 0
    mov qword [rbp-24], 0
_gc_prepare_insert_loop:
    mov rdx, [rbp-24]
    cmp rdx, [_gc_object_count]
    jge _gc_prepare_done
    mov r8, [_gc_objects]
    mov rcx, [r8+rdx*8]
    call _gc_table_insert
    inc qword [rbp-24]
    jmp _gc_prepare_insert_loop
_gc_prepare_done:
    mov rsp, rbp
    pop rbp
    ret

; Mark one exact large candidate and enqueue it once. rcx=candidate.
_gc_mark_large_candidate:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    call _gc_lookup
    cmp rax, -1
    je _gc_mark_large_done
    mov r8, [_gc_marks]
    movzx ecx, byte [r8+rax]
    test ecx, ecx
    jnz _gc_mark_large_done
    mov byte [r8+rax], 1
    mov r9, [_gc_sizes]
    cmp qword [r9+rax*8], 0
    jl _gc_mark_large_done
    mov r9, [_gc_work]
    mov r10, [_gc_work_count]
    add rax, rax
    mov [r9+r10*8], rax
    inc r10
    mov [_gc_work_count], r10
_gc_mark_large_done:
    mov rsp, rbp
    pop rbp
    ret

; Mark an exact small-slot base (unsigned bounds). Leaf function; preserves rbx/rsi/rdi.
; Returns 1 if address is inside arena, 0 otherwise.
_gc_mark_small_candidate:
    mov r8, [_gc_small_arena]
    cmp rcx, r8
    jb _gc_mark_small_outside
    cmp rcx, [_gc_small_arena_end]
    jae _gc_mark_small_outside
    sub rcx, r8                     ; arena byte offset
    mov r9, rcx
    mov rdx, rcx
    mov cl, 16
    shr r9, cl                      ; page index
    cmp r9, [_gc_small_page_count]
    jge _gc_mark_small_owned
    and rdx, 65535                  ; page byte offset (0..65535)
    mov r8, [_gc_small_page_classes]
    movzx r10d, byte [r8+r9]
    test r10d, r10d
    jz _gc_mark_small_owned
    dec r10                         ; class index (0..7)
    lea r8, [_gc_class_recip]
    mov rax, [r8+r10*8]
    imul rax, rdx
    mov cl, 22
    shr rax, cl                     ; exact floor(offset / slot_size) for 0..65535
    lea r8, [_gc_class_sizes]
    mov r11, [r8+r10*8]             ; slot size
    imul r11, rax
    cmp r11, rdx
    jne _gc_mark_small_owned        ; not an exact slot base
    mov r8, [_gc_small_page_bumps]
    cmp rax, [r8+r9*8]
    jge _gc_mark_small_owned
    mov r8, [_gc_small_page_alloc_maps]
    mov r8, [r8+r9*8]
    movzx r10d, byte [r8+rax]
    test r10d, r10d
    jz _gc_mark_small_owned
    mov r8, [_gc_small_page_mark_maps]
    mov r8, [r8+r9*8]
    movzx ecx, byte [r8+rax]
    test ecx, ecx
    jnz _gc_mark_small_owned
    mov byte [r8+rax], 1
    cmp r10, 2
    je _gc_mark_small_owned         ; no-scan slot: mark only, do not enqueue
    mov cl, 13
    shl r9, cl                      ; page_idx * 8192
    add r9, rax
    add r9, r9
    inc r9
    mov r8, [_gc_work]
    mov r10, [_gc_work_count]
    mov [r8+r10*8], r9
    inc r10
    mov [_gc_work_count], r10
_gc_mark_small_owned:
    mov eax, 1
    ret
_gc_mark_small_outside:
    xor eax, eax
    ret

; Mark one candidate (small or large). rcx=candidate.
_gc_mark_candidate:
    mov rax, rcx
    and rax, 7
    jnz _gc_mark_candidate_ret
    cmp rcx, [_gc_small_arena]
    jb _gc_mark_candidate_large
    cmp rcx, [_gc_small_arena_end]
    jb _gc_mark_small_candidate
_gc_mark_candidate_large:
    cmp rcx, [_gc_low_addr]
    jb _gc_mark_candidate_ret
    cmp rcx, [_gc_high_addr]
    ja _gc_mark_candidate_ret
    jmp _gc_mark_large_candidate
_gc_mark_candidate_ret:
    ret

; Scan explicit global root [_argv] and every aligned 8-byte word on active stack.
_gc_mark_roots:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov rcx, [_argv]
    call _gc_mark_candidate
    mov rax, rsp
    mov [rbp-8], rax
    mov rax, [_gc_stack_high]
    mov [rbp-16], rax
_gc_mark_stack_loop:
    mov r8, [rbp-8]
    cmp r8, [rbp-16]
    jae _gc_mark_roots_done
    mov rcx, [r8]
    add r8, 8
    mov [rbp-8], r8
    call _gc_mark_candidate
    jmp _gc_mark_stack_loop
_gc_mark_roots_done:
    mov rsp, rbp
    pop rbp
    ret

; Transitively scan every marked payload as aligned 8-byte words.
; Inline range + alignment filtering skips zeros/small ints/non-heap words with 0 calls.
_gc_drain_marks:
    push rbp
    mov rbp, rsp
    sub rsp, 80
    mov [rbp-8], rbx
    mov [rbp-16], rsi
    mov [rbp-24], rdi
    mov rdi, [_gc_small_arena]
    mov rax, [_gc_small_arena_end]
    mov [rbp-40], rax
    mov rax, [_gc_low_addr]
    mov [rbp-48], rax
    mov rax, [_gc_high_addr]
    mov [rbp-56], rax
_gc_drain_next_object:
    mov rax, [_gc_work_count]
    test rax, rax
    jz _gc_drain_done
    dec rax
    mov [_gc_work_count], rax
    mov r8, [_gc_work]
    mov rax, [r8+rax*8]
    mov r9, rax
    and r9, 1
    jnz _gc_drain_small_object
    mov cl, 1
    shr rax, cl
    mov r8, [_gc_objects]
    mov rbx, [r8+rax*8]             ; cur ptr
    mov r8, [_gc_sizes]
    mov rsi, [r8+rax*8]             ; size (>0, since no-scan large objects are not enqueued)
    mov cl, 3
    shr rsi, cl
    shl rsi, cl
    add rsi, rbx                    ; end ptr (multiple of 8)
    jmp _gc_drain_payload_loop
_gc_drain_small_object:
    mov cl, 1
    shr rax, cl
    mov r9, rax
    and r9, 8191                    ; slot index
    mov r10, rax
    mov cl, 13
    shr r10, cl                     ; page index
    mov r8, [_gc_small_page_classes]
    movzx ecx, byte [r8+r10]
    dec rcx
    lea r8, [_gc_class_sizes]
    mov rsi, [r8+rcx*8]             ; slot size (always multiple of 8)
    mov cl, 16
    shl r10, cl
    imul r9, rsi
    add r10, r9
    add r10, rdi
    mov rbx, r10                    ; cur ptr
    add rsi, rbx                    ; end ptr
_gc_drain_payload_loop:
    cmp rbx, rsi
    jae _gc_drain_next_object
    mov rcx, [rbx]
    add rbx, 8
    mov rax, rcx
    and rax, 7
    jnz _gc_drain_payload_loop
    cmp rcx, rdi
    jb _gc_drain_check_large
    cmp rcx, [rbp-40]
    jb _gc_drain_call_small
_gc_drain_check_large:
    cmp rcx, [rbp-48]
    jb _gc_drain_payload_loop
    cmp rcx, [rbp-56]
    ja _gc_drain_payload_loop
    call _gc_mark_large_candidate
    jmp _gc_drain_payload_loop
_gc_drain_call_small:
    call _gc_mark_small_candidate
    jmp _gc_drain_payload_loop
_gc_drain_done:
    mov rbx, [rbp-8]
    mov rsi, [rbp-16]
    mov rdi, [rbp-24]
    mov rsp, rbp
    pop rbp
    ret

; Sweep large objects and compact persistent side tables in place.
_gc_sweep_large:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov qword [rbp-8], 0
    mov qword [rbp-16], 0
    mov qword [rbp-24], 0
_gc_sweep_large_loop:
    mov rax, [rbp-8]
    cmp rax, [_gc_object_count]
    jge _gc_sweep_large_done
    mov r8, [_gc_marks]
    movzx ecx, byte [r8+rax]
    test ecx, ecx
    jz _gc_sweep_large_dead
    mov r9, [_gc_objects]
    mov r10, [r9+rax*8]
    mov r8, [_gc_sizes]
    mov r11, [r8+rax*8]
    mov rdx, [rbp-16]
    mov [r9+rdx*8], r10
    mov [r8+rdx*8], r11
    inc qword [rbp-16]
    mov rax, r11
    test rax, rax
    jns _gc_sweep_large_pos
    neg rax
_gc_sweep_large_pos:
    cmp rax, 8
    jge _gc_sweep_large_charge
    mov rax, 8
_gc_sweep_large_charge:
    add [rbp-24], rax
    jmp _gc_sweep_large_next
_gc_sweep_large_dead:
    mov r8, [_gc_objects]
    mov rcx, [r8+rax*8]
    call _os_raw_free
_gc_sweep_large_next:
    inc qword [rbp-8]
    jmp _gc_sweep_large_loop
_gc_sweep_large_done:
    mov rax, [rbp-16]
    mov [_gc_object_count], rax
    mov rax, [rbp-24]
    mov [_gc_live_bytes], rax
    mov rsp, rbp
    pop rbp
    ret

; Sweep small slots across all 8 size classes and rebuild available-page chains.
_gc_sweep_small:
    push rbp
    mov rbp, rsp
    sub rsp, 96
    mov r8, [_gc_small_available_heads]
    xor ecx, ecx
_gc_sweep_clear_heads:
    cmp rcx, 8
    jge _gc_sweep_heads_cleared
    mov qword [r8+rcx*8], 0
    inc rcx
    jmp _gc_sweep_clear_heads
_gc_sweep_heads_cleared:
    mov qword [rbp-8], 0            ; page index
    mov qword [rbp-24], 0           ; live count
    mov qword [rbp-32], 0           ; live bytes
_gc_sweep_small_page:
    mov rax, [rbp-8]
    cmp rax, [_gc_small_page_count]
    jge _gc_sweep_small_done
    mov r8, [_gc_small_page_classes]
    movzx ecx, byte [r8+rax]
    mov [rbp-40], rcx               ; class id (1..8)
    dec rcx
    lea r9, [_gc_class_sizes]
    mov r10, [r9+rcx*8]
    mov [rbp-48], r10               ; slot size
    lea r9, [_gc_class_slots]
    mov r10, [r9+rcx*8]
    mov [rbp-56], r10               ; slots per page
    mov rdx, [rbp-24]
    mov [rbp-64], rdx              ; live count before this page
    mov r8, [_gc_small_page_bumps]
    cmp qword [r8+rax*8], -1
    je _gc_sweep_small_page_done
    mov qword [rbp-16], 0           ; slot index
_gc_sweep_small_slot:
    mov rax, [rbp-16]
    cmp rax, [rbp-56]
    jge _gc_sweep_small_page_done
    mov r9, [rbp-8]
    mov r8, [_gc_small_page_alloc_maps]
    mov r8, [r8+r9*8]
    movzx ecx, byte [r8+rax]
    test ecx, ecx
    jz _gc_sweep_small_next_slot
    mov r8, [_gc_small_page_mark_maps]
    mov r8, [r8+r9*8]
    movzx ecx, byte [r8+rax]
    test ecx, ecx
    jz _gc_sweep_small_dead
    mov byte [r8+rax], 0
    inc qword [rbp-24]
    mov r8, [rbp-48]
    add [rbp-32], r8
    jmp _gc_sweep_small_next_slot
_gc_sweep_small_dead:
    mov r8, [_gc_small_page_alloc_maps]
    mov r8, [r8+r9*8]
    mov byte [r8+rax], 0
    mov r10, r9
    imul r10, 65536
    mov r11, rax
    imul r11, [rbp-48]
    add r10, r11
    add r10, [_gc_small_arena]
    mov r8, [_gc_small_page_free_heads]
    mov r11, [r8+r9*8]
    mov [r10], r11
    inc rax
    mov [r8+r9*8], rax
_gc_sweep_small_next_slot:
    inc qword [rbp-16]
    jmp _gc_sweep_small_slot
_gc_sweep_small_page_done:
    mov rax, [rbp-8]
    cmp qword [_gc_trim_requested], 0
    je _gc_sweep_small_page_link_check
    mov r8, [_gc_small_page_bumps]
    cmp qword [r8+rax*8], -1
    je _gc_sweep_small_page_link_check
    mov rdx, [rbp-24]
    cmp rdx, [rbp-64]
    jne _gc_sweep_small_page_link_check
    ; All slots are dead. The maps are already clear.
    ; Keep class and maps, reset intrusive free list and recommit on reuse.
    imul rax, 65536
    add rax, [_gc_small_arena]
    mov rcx, rax
    mov rdx, 65536
    call _os_arena_decommit
    test rax, rax
    jz _gc_sweep_small_page_link_reload
    mov rax, [rbp-8]
    mov r8, [_gc_small_page_bumps]
    mov qword [r8+rax*8], -1
    mov r8, [_gc_small_page_free_heads]
    mov qword [r8+rax*8], 0
_gc_sweep_small_page_link_reload:
    mov rax, [rbp-8]
_gc_sweep_small_page_link_check:
    mov r8, [_gc_small_page_next]
    mov qword [r8+rax*8], 0
    mov r9, [_gc_small_page_free_heads]
    cmp qword [r9+rax*8], 0
    jne _gc_sweep_small_link_page
    mov r9, [_gc_small_page_bumps]
    mov r10, [r9+rax*8]
    cmp r10, [rbp-56]
    jge _gc_sweep_small_next_page
_gc_sweep_small_link_page:
    mov rcx, [rbp-40]
    dec rcx
    mov r8, [_gc_small_available_heads]
    mov r9, [r8+rcx*8]
    mov r10, [_gc_small_page_next]
    mov [r10+rax*8], r9
    inc rax
    mov [r8+rcx*8], rax
_gc_sweep_small_next_page:
    inc qword [rbp-8]
    jmp _gc_sweep_small_page
_gc_sweep_small_done:
    mov rax, [rbp-24]
    mov [_gc_small_object_count], rax
    mov rax, [rbp-32]
    mov [_gc_small_live_bytes], rax
    add [_gc_live_bytes], rax
    mov rax, [_gc_live_bytes]
    add rax, rax
    cmp rax, 8388608
    jge _gc_sweep_threshold_ok
    mov rax, 8388608
_gc_sweep_threshold_ok:
    mov [_gc_threshold], rax
    mov rsp, rbp
    pop rbp
    ret

_gc_release_collection:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov rcx, [_gc_table]
    call _os_raw_free
    mov rcx, [_gc_marks]
    call _os_raw_free
    mov rcx, [_gc_work]
    call _os_raw_free
    mov qword [_gc_table], 0
    mov qword [_gc_marks], 0
    mov qword [_gc_work], 0
    mov qword [_gc_table_capacity], 0
    mov qword [_gc_work_count], 0
    mov rsp, rbp
    pop rbp
    ret

_gc_collect:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    call _gc_prepare_collection
    call _gc_mark_roots
    call _gc_drain_marks
    call _gc_sweep_large
    call _gc_sweep_small
    call _gc_release_collection
    mov rax, [_gc_collections]
    inc rax
    mov [_gc_collections], rax
    mov rsp, rbp
    pop rbp
    ret

; Managed zeroed allocation. rcx=requested byte count, returns rax=pointer.
; _rt_alloc_noscan marks pointer-free payloads (bytes, strings, scalar <8B arrays)
; so mark skips scanning their contents.
; Spills all active registers onto stack before any potential GC cycle and
; preserves callee-saved rbx/rsi/rdi.
_rt_alloc_noscan:
    push rbp
    mov rbp, rsp
    sub rsp, 128
    mov qword [rbp-112], 1
    jmp _rt_alloc_save
_rt_alloc:
    push rbp
    mov rbp, rsp
    sub rsp, 128
    mov qword [rbp-112], 0
_rt_alloc_save:
    mov [rbp-8], rcx
    mov [rbp-16], rax
    mov [rbp-24], rdx
    mov [rbp-32], r8
    mov [rbp-40], r9
    mov [rbp-48], r10
    mov [rbp-56], r11
    mov [rbp-64], rbx
    mov [rbp-72], rsi
    mov [rbp-80], rdi
    test rcx, rcx
    jns _rt_alloc_size_ok
    mov ecx, 1
    call _rt_exit
_rt_alloc_size_ok:
    mov rax, rcx
    cmp rax, 8
    jge _rt_alloc_charge_ok
    mov rax, 8
_rt_alloc_charge_ok:
    mov [rbp-120], rax
    mov r8, [_gc_auto_enabled]
    test r8, r8
    jz _rt_alloc_after_gc
    add rax, [_gc_live_bytes]
    cmp rax, [_gc_threshold]
    jl _rt_alloc_after_gc
    call _gc_collect
_rt_alloc_after_gc:
    mov rax, [rbp-8]
    cmp rax, 256
    jg _rt_alloc_large
    mov rcx, rax
    mov rdx, [rbp-112]
    call _gc_small_alloc
    jmp _rt_alloc_return
_rt_alloc_large:
    call _gc_ensure_object_capacity
    mov rcx, [rbp-8]
    call _os_raw_try_alloc
    test rax, rax
    jnz _rt_alloc_record
    call _gc_collect
    mov rcx, [rbp-8]
    call _os_raw_try_alloc
    test rax, rax
    jnz _rt_alloc_record
    mov ecx, 1
    call _rt_exit
_rt_alloc_record:
    mov r8, [_gc_low_addr]
    cmp rax, r8
    jae _rt_alloc_check_high
    mov [_gc_low_addr], rax
_rt_alloc_check_high:
    mov r8, [_gc_high_addr]
    cmp rax, r8
    jbe _rt_alloc_bounds_done
    mov [_gc_high_addr], rax
_rt_alloc_bounds_done:
    mov r8, [_gc_object_count]
    mov r9, [_gc_objects]
    mov [r9+r8*8], rax
    mov r9, [_gc_sizes]
    mov r10, [rbp-8]
    cmp qword [rbp-112], 0
    je _rt_alloc_store_size
    neg r10
_rt_alloc_store_size:
    mov [r9+r8*8], r10
    inc r8
    mov [_gc_object_count], r8
    mov r8, [_gc_live_bytes]
    add r8, [rbp-120]
    mov [_gc_live_bytes], r8
_rt_alloc_return:
    mov rbx, [rbp-64]
    mov rsi, [rbp-72]
    mov rdi, [rbp-80]
    mov rsp, rbp
    pop rbp
    ret

; Explicit stop-the-world GC cycle. Spills callee-saved registers for stack scan.
_rt_gc_collect:
    push rbp
    mov rbp, rsp
    sub rsp, 96
    mov [rbp-8], rbx
    mov [rbp-16], rsi
    mov [rbp-24], rdi
    mov qword [_gc_trim_requested], 1
    call _gc_collect
    mov qword [_gc_trim_requested], 0
    mov rbx, [rbp-8]
    mov rsi, [rbp-16]
    mov rdi, [rbp-24]
    xor eax, eax
    mov rsp, rbp
    pop rbp
    ret

; Toggle automatic threshold GC. rcx=0 disables, nonzero enables. Returns previous state (0 or 1).
_rt_gc_set_auto:
    mov rax, [_gc_auto_enabled]
    xor edx, edx
    test rcx, rcx
    jz _rt_gc_set_auto_store
    mov edx, 1
_rt_gc_set_auto_store:
    mov [_gc_auto_enabled], rdx
    ret

; Read GC counters: 0=live_bytes, 1=threshold, 2=collections, 3=auto_enabled.
_rt_gc_stat:
    cmp rcx, 0
    je _rt_gc_stat_live
    cmp rcx, 1
    je _rt_gc_stat_threshold
    cmp rcx, 2
    je _rt_gc_stat_collections
    cmp rcx, 3
    je _rt_gc_stat_auto
    xor eax, eax
    ret
_rt_gc_stat_live:
    mov rax, [_gc_live_bytes]
    ret
_rt_gc_stat_threshold:
    mov rax, [_gc_threshold]
    ret
_rt_gc_stat_collections:
    mov rax, [_gc_collections]
    ret
_rt_gc_stat_auto:
    mov rax, [_gc_auto_enabled]
    ret
