; ── Linux x86-64 static syscall OS runtime (zero libc) ──

section .data
_host_os_bytes:
    db 108, 105, 110, 117, 120, 0
_host_os_obj:
    dq _host_os_bytes
    dq 5
; Kernel-provided envp vector on the original initial stack.
_os_envp_ptr:
    dq 0

section .text

; ── _rt_init: initialize GC and argv from Linux kernel entry stack pointer ──
; rcx = initial rsp at _start ([rcx] = argc, [rcx+8] = argv[0], ..., above main's frame)
_rt_init:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov [rbp-8], rcx
    mov rdx, [rcx]                   ; argc
    lea r8, [rcx+rdx*8+16]          ; address of envp[0] after argv NULL
    mov [_os_envp_ptr], r8
    and rcx, -8
    mov [_gc_stack_high], rcx
    call _gc_init
    mov rcx, [rbp-8]
    call _argv_init
    mov [_argv], rax
    mov rsp, rbp
    pop rbp
    ret

; ── _os_raw_try_alloc: raw zeroed mmap allocation with 16-byte length header ──
; rcx = byte count, returns rax = pointer or 0 on failure
_os_raw_try_alloc:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    cmp rcx, 0
    jg _os_raw_try_alloc_align
    mov rcx, 8
_os_raw_try_alloc_align:
    add rcx, 16
    add rcx, 4095
    and rcx, -4096
    mov [rbp-8], rcx
    ; sys_mmap(NULL, total, PROT_READ|PROT_WRITE=3, MAP_PRIVATE|MAP_ANON=34, -1, 0)
    mov eax, 9
    xor edi, edi
    mov rsi, rcx
    mov edx, 3
    mov r10d, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    test rax, rax
    jl _os_raw_try_alloc_fail
    mov rdx, [rbp-8]
    mov [rax], rdx
    mov qword [rax+8], 0
    add rax, 16
    mov rsp, rbp
    pop rbp
    ret
_os_raw_try_alloc_fail:
    xor eax, eax
    mov rsp, rbp
    pop rbp
    ret

; ── _os_raw_free: release a raw mmap block via munmap ──
; rcx = pointer (ignored if 0)
_os_raw_free:
    test rcx, rcx
    jz _os_raw_free_done
    lea rdi, [rcx-16]
    mov rsi, [rdi]
    mov eax, 11             ; sys_munmap
    syscall
_os_raw_free_done:
    ret

; ── _os_arena_reserve: reserve virtual address space for GC slab arena ──
; rcx = size in bytes, returns rax = base or 0
_os_arena_reserve:
    ; sys_mmap(NULL, size, PROT_NONE=0, MAP_PRIVATE|MAP_ANON|MAP_NORESERVE=0x4022, -1, 0)
    mov eax, 9
    xor edi, edi
    mov rsi, rcx
    xor edx, edx
    mov r10d, 16418
    mov r8, -1
    xor r9d, r9d
    syscall
    test rax, rax
    jl _os_arena_reserve_fail
    ret
_os_arena_reserve_fail:
    xor eax, eax
    ret

; ── _os_arena_commit: commit one slab page inside reserved arena via mprotect ──
; rcx = address, rdx = size in bytes, returns rax = addr or 0
_os_arena_commit:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov [rbp-8], rcx
    mov rdi, rcx
    mov rsi, rdx
    mov edx, 3              ; PROT_READ|PROT_WRITE
    mov eax, 10             ; sys_mprotect
    syscall
    test rax, rax
    jnz _os_arena_commit_fail
    mov rax, [rbp-8]
    mov rsp, rbp
    pop rbp
    ret
_os_arena_commit_fail:
    xor eax, eax
    mov rsp, rbp
    pop rbp
    ret

; Discard anonymous physical pages while retaining virtual addresses.
_os_arena_decommit:
    mov rdi, rcx
    mov rsi, rdx
    mov edx, 4              ; MADV_DONTNEED
    mov eax, 28             ; sys_madvise
    syscall
    test rax, rax
    jnz _os_arena_decommit_fail
    mov eax, 1
    ret
_os_arena_decommit_fail:
    xor eax, eax
    ret

; ── _rt_exit: terminate process with exit code in rcx ──
_os_envp:
    mov rax, [_os_envp_ptr]
    ret

_rt_exit:
    mov rdi, rcx
    mov eax, 231            ; sys_exit_group
    syscall

; ── _rt_print: write str bytes to stdout (fd 1) ──
; rcx = &str { data, len }
_rt_print:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov rax, [rcx]
    mov [rbp-8], rax        ; buf
    mov rax, [rcx+8]
    mov [rbp-16], rax       ; len
    mov qword [rbp-24], 0   ; written
_rt_print_loop:
    mov rax, [rbp-24]
    cmp rax, [rbp-16]
    jge _rt_print_done
    mov edi, 1              ; stdout
    mov rsi, [rbp-8]
    add rsi, rax
    mov rdx, [rbp-16]
    sub rdx, rax
    mov eax, 1              ; sys_write
    syscall
    test rax, rax
    jle _rt_print_done
    add [rbp-24], rax
    jmp _rt_print_loop
_rt_print_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _rt_eprint: write str bytes to stderr (fd 2) ──
; rcx = &str { data, len }
_rt_eprint:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov rax, [rcx]
    mov [rbp-8], rax        ; buf
    mov rax, [rcx+8]
    mov [rbp-16], rax       ; len
    mov qword [rbp-24], 0   ; written
_rt_eprint_loop:
    mov rax, [rbp-24]
    cmp rax, [rbp-16]
    jge _rt_eprint_done
    mov edi, 2              ; stderr
    mov rsi, [rbp-8]
    add rsi, rax
    mov rdx, [rbp-16]
    sub rdx, rax
    mov eax, 1              ; sys_write
    syscall
    test rax, rax
    jle _rt_eprint_done
    add [rbp-24], rax
    jmp _rt_eprint_loop
_rt_eprint_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _host_os: return static str "linux" ──
_host_os:
    lea rax, [_host_os_obj]
    ret

; ── _rt_syscall: invoke Linux x86-64 syscall(nr, a1..a6) -> rax ──
; Qi calling convention: rcx=nr, rdx=a1, r8=a2, r9=a3, [rbp+48]=a4, [rbp+56]=a5, [rbp+64]=a6
; Linux syscall ABI:     rax=nr, rdi=a1, rsi=a2, rdx=a3, r10=a4, r8=a5, r9=a6
_rt_syscall:
    push rbp
    mov rbp, rsp
    push rdi
    push rsi
    mov rax, rcx
    mov rdi, rdx
    mov rsi, r8
    mov rdx, r9
    mov r10, [rbp+48]
    mov r8, [rbp+56]
    mov r9, [rbp+64]
    syscall
    pop rsi
    pop rdi
    pop rbp
    ret

; ── _file_exists: return 1 if path can be opened for reading, 0 otherwise ──
; rcx = &path str
_file_exists:
    push rbp
    mov rbp, rsp
    sub rsp, 16
    mov [rbp-8], rcx
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_file_exists_scan:
    cmp r9, r8
    jge _file_exists_open
    cmp byte [rdx+r9], 0
    je _file_exists_no
    inc r9
    jmp _file_exists_scan
_file_exists_open:
    mov rcx, [rbp-8]
    mov rdi, [rcx]
    xor esi, esi            ; O_RDONLY
    xor edx, edx
    mov eax, 2              ; sys_open
    syscall
    test rax, rax
    jl _file_exists_no
    mov rdi, rax
    mov eax, 3              ; sys_close
    syscall
    mov rax, 1
    jmp _file_exists_done
_file_exists_no:
    xor eax, eax
_file_exists_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _argv_init: convert Linux kernel stack (argc, argv[]) into str[] ──
; rcx = initial rsp at _start
; returns: rax = pointer to { data: &&str, len: i64, cap: i64 }
_argv_init:
    push rbp
    mov rbp, rsp
    sub rsp, 48
    mov rax, [rcx]
    mov [rbp-8], rax        ; argc
    lea rax, [rcx+8]
    mov [rbp-16], rax       ; &argv[0]
    mov qword [rbp-24], 0   ; index

    mov rcx, 24
    call _rt_alloc
    mov [rbp-32], rax       ; str[] header

_argv_loop:
    mov rax, [rbp-24]
    cmp rax, [rbp-8]
    jge _argv_done
    mov rdx, [rbp-16]
    mov r8, [rdx+rax*8]     ; cstr = argv[i]
    xor r9, r9              ; len = 0
_argv_strlen:
    cmp byte [r8+r9], 0
    je _argv_push_one
    inc r9
    jmp _argv_strlen
_argv_push_one:
    mov rcx, r8
    mov rdx, r9
    call _str_alloc
    mov rcx, [rbp-32]
    mov rdx, rax
    mov r8, 8
    call _arr_push
    inc qword [rbp-24]
    jmp _argv_loop
_argv_done:
    mov rax, [rbp-32]
    mov rsp, rbp
    pop rbp
    ret

; ── _read_file: read a whole file into a fresh mutable u8[] ──
; rcx = &path str
; returns: rax = &u8[] { data, len, cap }; empty on failure
_read_file:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx        ; &path
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_read_file_path_scan:
    cmp r9, r8
    jge _read_file_path_ok
    cmp byte [rdx+r9], 0
    je _read_file_empty
    inc r9
    jmp _read_file_path_scan
_read_file_path_ok:
    mov rcx, [rbp-8]
    mov rdi, [rcx]
    xor esi, esi            ; O_RDONLY
    xor edx, edx
    mov eax, 2              ; sys_open
    syscall
    test rax, rax
    jl _read_file_empty
    mov [rbp-16], rax       ; fd
    ; size = lseek(fd, 0, SEEK_END=2)
    mov rdi, rax
    xor esi, esi
    mov edx, 2
    mov eax, 8              ; sys_lseek
    syscall
    test rax, rax
    jl _read_file_close_empty
    mov [rbp-24], rax       ; size
    ; rewind: lseek(fd, 0, SEEK_SET=0)
    mov rdi, [rbp-16]
    xor esi, esi
    xor edx, edx
    mov eax, 8              ; sys_lseek
    syscall
    ; buf = _rt_alloc_noscan(size + 1)
    mov rcx, [rbp-24]
    inc rcx
    call _rt_alloc_noscan
    mov [rbp-32], rax       ; buf
    mov qword [rbp-40], 0   ; total read
_read_file_loop:
    mov rax, [rbp-40]
    cmp rax, [rbp-24]
    jge _read_file_finish
    mov rdi, [rbp-16]
    mov rsi, [rbp-32]
    add rsi, rax
    mov rdx, [rbp-24]
    sub rdx, rax
    xor eax, eax            ; sys_read
    syscall
    test rax, rax
    jle _read_file_finish
    add [rbp-40], rax
    jmp _read_file_loop
_read_file_finish:
    mov rdi, [rbp-16]
    mov eax, 3              ; sys_close
    syscall
    mov rcx, 24
    call _rt_alloc
    mov rcx, rax
    mov rdx, [rbp-32]
    mov [rcx], rdx
    mov rdx, [rbp-40]
    mov [rcx+8], rdx
    mov [rcx+16], rdx
    mov rax, rcx
    jmp _read_file_done
_read_file_close_empty:
    mov rdi, [rbp-16]
    mov eax, 3              ; sys_close
    syscall
_read_file_empty:
    lea rcx, [_read_file_empty_data]
    xor edx, edx
    call _embed_bytes
_read_file_done:
    mov rsp, rbp
    pop rbp
    ret
_read_file_empty_data:
    db 0

; ── _write_file: write a whole u8[] payload to a file ──
; rcx = &path str, rdx = data pointer, r8 = len
; Automatically sets mode 0755 when writing an ELF binary (\x7fELF).
; returns: rax = len on success, or -1 on failure
_write_file:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx        ; &path
    mov [rbp-16], rdx       ; data
    mov [rbp-24], r8        ; len
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_write_file_path_scan:
    cmp r9, r8
    jge _write_file_path_ok
    cmp byte [rdx+r9], 0
    je _write_file_fail
    inc r9
    jmp _write_file_path_scan
_write_file_path_ok:
    mov qword [rbp-48], 420 ; 0644 default mode
    cmp qword [rbp-24], 4
    jl _write_file_open
    mov r8, [rbp-16]
    mov eax, [r8]
    cmp eax, 0x464c457f     ; "\x7fELF"
    jne _write_file_open
    mov qword [rbp-48], 493 ; 0755 executable mode
_write_file_open:
    mov rcx, [rbp-8]
    mov rdi, [rcx]
    mov esi, 577            ; O_WRONLY | O_CREAT | O_TRUNC
    mov rdx, [rbp-48]
    mov eax, 2              ; sys_open
    syscall
    test rax, rax
    jl _write_file_fail
    mov [rbp-32], rax       ; fd
    cmp qword [rbp-48], 493
    jne _write_file_start_loop
    ; Ensure executable permission even when overwriting an existing file.
    mov rdi, rax
    mov esi, 493
    mov eax, 91             ; sys_fchmod
    syscall
_write_file_start_loop:
    mov qword [rbp-40], 0   ; total written
_write_file_loop:
    mov rax, [rbp-40]
    cmp rax, [rbp-24]
    jge _write_file_close_success
    mov rdi, [rbp-32]
    mov rsi, [rbp-16]
    add rsi, rax
    mov rdx, [rbp-24]
    sub rdx, rax
    mov eax, 1              ; sys_write
    syscall
    test rax, rax
    jle _write_file_close_fail
    add [rbp-40], rax
    jmp _write_file_loop
_write_file_close_success:
    mov rdi, [rbp-32]
    mov eax, 3              ; sys_close
    syscall
    mov rax, [rbp-24]
    jmp _write_file_done
_write_file_close_fail:
    mov rdi, [rbp-32]
    mov eax, 3              ; sys_close
    syscall
_write_file_fail:
    mov rax, -1
_write_file_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_run: fork + execve + wait4 for path (&str in rcx), return exit code (or -1) ──
_os_run:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_os_run_scan:
    cmp r9, r8
    jge _os_run_fork
    cmp byte [rdx+r9], 0
    je _os_run_fail
    inc r9
    jmp _os_run_scan
_os_run_fork:
    mov eax, 57                     ; sys_fork
    syscall
    test rax, rax
    jl _os_run_fail
    jz _os_run_child
    ; parent: wait4(pid, &wstatus, 0, NULL) with EINTR retry
    mov [rbp-48], rax               ; save child pid
_os_run_wait:
    mov rdi, [rbp-48]
    lea rsi, [rbp-16]
    mov qword [rbp-16], 0
    xor edx, edx
    xor r10d, r10d
    mov eax, 61                     ; sys_wait4
    syscall
    cmp rax, -4                     ; EINTR
    je _os_run_wait
    test rax, rax
    jl _os_run_fail
    mov eax, [rbp-16]
    mov rdx, rax
    and rdx, 127
    cmp rdx, 0
    jne _os_run_signaled
    mov ecx, 8
    shr rax, cl
    and rax, 255
    jmp _os_run_done
_os_run_signaled:
    mov rax, rdx
    add rax, 128
    jmp _os_run_done
_os_run_child:
    mov rcx, [rbp-8]
    mov rdi, [rcx]                  ; filename
    mov [rbp-32], rdi               ; argv[0] = filename
    mov qword [rbp-24], 0           ; argv[1] = NULL
    ; Match Windows os_run: inherit the caller's environment.
    ; This preserves Git proxy and config variables for dopant fetch on Linux.
    lea rsi, [rbp-32]
    mov rdx, [_os_envp_ptr]
    mov eax, 59                     ; sys_execve
    syscall
    mov edi, 127
    mov eax, 231                    ; sys_exit_group
    syscall
_os_run_fail:
    mov rax, -1
_os_run_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_remove: unlink file at path (&str in rcx), return 0 on success or -1 ──
_os_remove:
    push rbp
    mov rbp, rsp
    sub rsp, 16
    mov [rbp-8], rcx
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_os_remove_scan:
    cmp r9, r8
    jge _os_remove_do
    cmp byte [rdx+r9], 0
    je _os_remove_fail
    inc r9
    jmp _os_remove_scan
_os_remove_do:
    mov rcx, [rbp-8]
    mov rdi, [rcx]
    mov eax, 87                     ; sys_unlink
    syscall
    test rax, rax
    jl _os_remove_fail
    xor eax, eax
    jmp _os_remove_done
_os_remove_fail:
    mov rax, -1
_os_remove_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_pid: return current process ID via sys_getpid ──
_os_pid:
    mov eax, 39
    syscall
    ret

; ── _os_is_dir: return 1 if path (&str in rcx) is a directory, 0 otherwise ──
_os_is_dir:
    push rbp
    mov rbp, rsp
    sub rsp, 16
    mov [rbp-8], rcx
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_os_is_dir_scan:
    cmp r9, r8
    jge _os_is_dir_open
    cmp byte [rdx+r9], 0
    je _os_is_dir_no
    inc r9
    jmp _os_is_dir_scan
_os_is_dir_open:
    mov rcx, [rbp-8]
    mov rdi, [rcx]
    mov esi, 65536                  ; O_RDONLY | O_DIRECTORY (0x10000)
    xor edx, edx
    mov eax, 2                      ; sys_open
    syscall
    test rax, rax
    jl _os_is_dir_no
    mov rdi, rax
    mov eax, 3                      ; sys_close
    syscall
    mov rax, 1
    jmp _os_is_dir_done
_os_is_dir_no:
    xor eax, eax
_os_is_dir_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_list_dir: return str[] of entry names in dir (&str in rcx), excluding . and .. ──
_os_list_dir:
    push rbp
    mov rbp, rsp
    sub rsp, 80
    mov [rbp-8], rcx                ; &path
    mov rcx, 24
    call _rt_alloc
    mov [rbp-16], rax               ; out list
    mov rcx, [rbp-8]
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_os_ld_scan:
    cmp r9, r8
    jge _os_ld_open
    cmp byte [rdx+r9], 0
    je _os_ld_done
    inc r9
    jmp _os_ld_scan
_os_ld_open:
    mov rcx, [rbp-8]
    mov rdi, [rcx]
    mov esi, 65536                  ; O_RDONLY | O_DIRECTORY
    xor edx, edx
    mov eax, 2                      ; sys_open
    syscall
    test rax, rax
    jl _os_ld_done
    mov [rbp-24], rax               ; fd
    mov rcx, 4096
    call _rt_alloc
    mov [rbp-32], rax               ; dirent buf
_os_ld_read_chunk:
    mov rdi, [rbp-24]
    mov rsi, [rbp-32]
    mov edx, 4096
    mov eax, 217                    ; sys_getdents64
    syscall
    test rax, rax
    jle _os_ld_close
    mov [rbp-40], rax               ; nread
    mov qword [rbp-48], 0           ; pos
_os_ld_entry:
    mov rax, [rbp-48]
    cmp rax, [rbp-40]
    jge _os_ld_read_chunk
    mov r8, [rbp-32]
    add r8, rax
    movzx r9d, byte [r8+16]         ; d_reclen low byte
    movzx r10d, byte [r8+17]        ; d_reclen high byte
    mov cl, 8
    shl r10, cl
    or r9, r10
    mov [rbp-56], r9                ; reclen
    add r8, 19                      ; d_name
    xor r9, r9
_os_ld_strlen:
    cmp byte [r8+r9], 0
    je _os_ld_check_dot
    inc r9
    jmp _os_ld_strlen
_os_ld_check_dot:
    cmp r9, 1
    jne _os_ld_check_dotdot
    cmp byte [r8], 46
    je _os_ld_advance
_os_ld_check_dotdot:
    cmp r9, 2
    jne _os_ld_push
    cmp byte [r8], 46
    jne _os_ld_push
    cmp byte [r8+1], 46
    je _os_ld_advance
_os_ld_push:
    mov rcx, r8
    mov rdx, r9
    call _str_alloc
    mov rcx, [rbp-16]
    mov rdx, rax
    mov r8, 8
    call _arr_push
_os_ld_advance:
    mov rax, [rbp-48]
    add rax, [rbp-56]
    mov [rbp-48], rax
    jmp _os_ld_entry
_os_ld_close:
    mov rdi, [rbp-24]
    mov eax, 3                      ; sys_close
    syscall
_os_ld_done:
    mov rax, [rbp-16]
    mov rsp, rbp
    pop rbp
    ret
