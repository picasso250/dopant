; ── Windows x86-64 OS runtime (kernel32.dll) ──
extern ExitProcess
extern GetStdHandle
extern WriteFile
extern CreateFileA
extern ReadFile
extern CloseHandle
extern GetFileSize
extern GetCommandLineW
extern WideCharToMultiByte
extern MultiByteToWideChar
extern CreateFileW
extern HeapAlloc
extern HeapFree
extern VirtualAlloc
extern VirtualFree
extern GetProcessHeap
extern CreateProcessA
extern WaitForSingleObject
extern GetExitCodeProcess
extern DeleteFileA
extern GetCurrentProcessId
extern GetFileAttributesA
extern FindFirstFileA
extern FindNextFileA
extern FindClose

section .data
_written:
    dd 0
_heap:
    dq 0
_host_os_bytes:
    db 119, 105, 110, 100, 111, 119, 115, 0
_host_os_obj:
    dq _host_os_bytes
    dq 7
_syscall_win_err_bytes:
    db 82, 85, 78, 84, 73, 77, 69, 32, 69, 82, 82, 79, 82, 58, 32, 115, 121, 115, 99, 97, 108, 108, 32, 105, 115, 32, 111, 110, 108, 121, 32, 115, 117, 112, 112, 111, 114, 116, 101, 100, 32, 111, 110, 32, 108, 105, 110, 117, 120, 10, 0
_syscall_win_err_obj:
    dq _syscall_win_err_bytes
    dq 50

section .text

; ── _rt_init: initialize Windows process heap, GC, and argv ──
; rcx = initial rsp at _start (above main's stack frame)
_rt_init:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    and rcx, -8
    mov [_gc_stack_high], rcx
    call GetProcessHeap
    mov [_heap], rax
    call _gc_init
    call _argv_init
    mov [_argv], rax
    mov rsp, rbp
    pop rbp
    ret

; ── _os_raw_try_alloc: raw zeroed HeapAlloc (returns 0 on OOM) ──
; rcx = byte count
_os_raw_try_alloc:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    cmp rcx, 0
    jg _os_raw_try_alloc_go
    mov rcx, 8
_os_raw_try_alloc_go:
    mov r8, rcx
    mov rcx, [_heap]
    mov edx, 8              ; HEAP_ZERO_MEMORY
    call HeapAlloc
    mov rsp, rbp
    pop rbp
    ret

; ── _os_raw_free: release a raw HeapAlloc block ──
; rcx = pointer (ignored if 0)
_os_raw_free:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    test rcx, rcx
    jz _os_raw_free_done
    mov r8, rcx
    mov rcx, [_heap]
    xor edx, edx
    call HeapFree
_os_raw_free_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_arena_reserve: reserve virtual address space for GC slab arena ──
; rcx = size in bytes, returns rax = base or 0
_os_arena_reserve:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov rdx, rcx
    xor ecx, ecx
    mov r8d, 8192           ; MEM_RESERVE
    mov r9d, 4              ; PAGE_READWRITE
    call VirtualAlloc
    mov rsp, rbp
    pop rbp
    ret

; ── _os_arena_commit: commit one slab page inside reserved arena ──
; rcx = address, rdx = size in bytes, returns rax = addr or 0
_os_arena_commit:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov r8d, 4096           ; MEM_COMMIT
    mov r9d, 4              ; PAGE_READWRITE
    call VirtualAlloc
    mov rsp, rbp
    pop rbp
    ret

; Return committed empty slab pages to the OS, preserving the reservation.
_os_arena_decommit:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    mov r8d, 16384          ; MEM_DECOMMIT
    call VirtualFree
    mov rsp, rbp
    pop rbp
    ret

; ── _rt_exit: terminate process with exit code in rcx ──
_rt_exit:
    and rsp, -16
    sub rsp, 32
    call ExitProcess

; ── _rt_print: write str bytes to stdout ──
; rcx = &str { data, len }
_rt_print:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx
    mov ecx, -11            ; STD_OUTPUT_HANDLE
    call GetStdHandle
    mov rcx, rax
    mov rax, [rbp-8]
    mov rdx, [rax]
    mov r8, [rax+8]
    lea r9, [_written]
    mov qword [rsp+32], 0
    call WriteFile
    mov rsp, rbp
    pop rbp
    ret

; ── _rt_eprint: write str bytes to stderr ──
; rcx = &str { data, len }
_rt_eprint:
    push rbp
    mov rbp, rsp
    sub rsp, 64
    mov [rbp-8], rcx
    mov ecx, -12            ; STD_ERROR_HANDLE
    call GetStdHandle
    mov rcx, rax
    mov rax, [rbp-8]
    mov rdx, [rax]
    mov r8, [rax+8]
    lea r9, [_written]
    mov qword [rsp+32], 0
    call WriteFile
    mov rsp, rbp
    pop rbp
    ret

; ── _host_os: return static str "windows" ──
_host_os:
    lea rax, [_host_os_obj]
    ret

; ── _rt_syscall: trap clearly on Windows (Linux-only escape hatch) ──
_rt_syscall:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    lea rcx, [_syscall_win_err_obj]
    call _rt_eprint
    mov ecx, 1
    call _rt_exit

; ── _os_utf8_path_wide: length-aware Qi UTF-8 str -> NUL-terminated UTF-16 ──
; rcx = &str; returns rax = new UTF-16 buffer, or 0 for invalid UTF-8.
_os_utf8_path_wide:
    push rbp
    mov rbp, rsp
    sub rsp, 96
    mov [rbp-8], rcx
    mov qword [rbp-16], 0
    mov rax, [rcx+8]
    inc rax
    mov [rbp-24], rax
    mov rcx, rax
    add rcx, rcx
    call _os_raw_try_alloc
    test rax, rax
    jz _os_utf8_path_error
    mov [rbp-16], rax
    mov r10, [rbp-8]
    mov ecx, 65001         ; CP_UTF8
    mov edx, 8             ; MB_ERR_INVALID_CHARS
    mov r8, [r10]
    mov r9, [r10+8]        ; exact byte length, not untrusted trailing NUL
    mov [rsp+32], rax
    mov rax, [rbp-24]
    mov [rsp+40], rax
    call MultiByteToWideChar
    test eax, eax
    jz _os_utf8_path_error
    mov rdx, [rbp-16]
    lea r10, [rdx+rax*2]
    mov byte [r10], 0
    mov byte [r10+1], 0
    mov rax, rdx
    jmp _os_utf8_path_done
_os_utf8_path_error:
    mov rcx, [rbp-16]
    call _os_raw_free
    xor eax, eax
_os_utf8_path_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _file_exists: return 1 if path can be opened for reading, 0 otherwise ──
; rcx = &path str
_file_exists:
    push rbp
    mov rbp, rsp
    sub rsp, 96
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
    call _os_utf8_path_wide
    test rax, rax
    jz _file_exists_no
    mov [rbp-16], rax
    mov rcx, rax
    mov edx, 0x80000000
    mov r8d, 1
    xor r9d, r9d
    mov dword [rsp+32], 3
    mov dword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    mov [rbp-24], rax
    mov rcx, [rbp-16]
    call _os_raw_free
    mov rax, [rbp-24]
    cmp rax, -1
    je _file_exists_no
    mov rcx, rax
    call CloseHandle
    mov rax, 1
    jmp _file_exists_done
_file_exists_no:
    xor eax, eax
_file_exists_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _argv_init: parse UTF-8 conversion of GetCommandLineW into argv: str[] ──
; returns: rax = pointer to { data: &&str, len: i64, cap: i64 }
; CRT-style quote/backslash decoding, in-place compaction of each argument.
_argv_init:
    push rbp
    mov rbp, rsp
    sub rsp, 128
    call GetCommandLineW
    mov [rbp-32], rax       ; UTF-16 command line
    ; Count WCHARs, including trailing NUL. A UTF-8 encoding needs at most
    ; 3 bytes per UTF-16 code unit (surrogate pairs need 4 per two units).
    xor r8, r8
_argv_utf16_count:
    mov rdx, [rbp-32]
    cmp word [rdx+r8*2], 0
    je _argv_utf16_allocate
    inc r8
    jmp _argv_utf16_count
_argv_utf16_allocate:
    mov rcx, r8
    imul rcx, 3
    inc rcx
    mov [rbp-40], rcx       ; capacity in UTF-8 bytes
    call _rt_alloc
    mov [rbp-8], rax        ; UTF-8 cursor
    mov [rbp-48], rax       ; exact GC root for the entire UTF-8 allocation
    mov ecx, 65001         ; CP_UTF8
    xor edx, edx
    mov r8, [rbp-32]
    mov r9d, -1            ; include final NUL
    mov [rsp+32], rax      ; lpMultiByteStr
    mov rax, [rbp-40]
    mov [rsp+40], rax      ; cbMultiByte
    mov qword [rsp+48], 0 ; lpDefaultChar
    mov qword [rsp+56], 0 ; lpUsedDefaultChar
    call WideCharToMultiByte
    test eax, eax
    jnz _argv_utf8_ready
    mov ecx, 1
    call _rt_exit
_argv_utf8_ready:
    mov rcx, 24
    call _rt_alloc
    mov [rbp-16], rax       ; header

_argv_skip_ws:
    mov r8, [rbp-8]
    mov al, [r8]
    cmp al, 0
    je _argv_done
    cmp al, 32
    je _argv_advance_ws
    cmp al, 9
    je _argv_advance_ws
    jmp _argv_arg_start
_argv_advance_ws:
    inc qword [rbp-8]
    jmp _argv_skip_ws
_argv_arg_start:
    mov r8, [rbp-8]         ; read cursor
    mov r9, r8              ; write cursor (never ahead of read)
    mov [rbp-24], r8        ; compacted argument start
    xor r11, r11            ; inside quotes
_argv_scan:
    mov al, [r8]
    cmp al, 0
    je _argv_emit
    test r11, r11
    jnz _argv_scan_char
    cmp al, 32
    je _argv_emit
    cmp al, 9
    je _argv_emit
_argv_scan_char:
    xor r10, r10
_argv_count_slashes:
    cmp byte [r8], 92
    jne _argv_after_slashes
    inc r8
    inc r10
    jmp _argv_count_slashes
_argv_after_slashes:
    cmp byte [r8], 34
    jne _argv_copy_slashes
    ; Before a quote, each pair of backslashes emits one backslash.
_argv_pair_slashes:
    cmp r10, 2
    jl _argv_quote
    mov byte [r9], 92
    inc r9
    sub r10, 2
    jmp _argv_pair_slashes
_argv_quote:
    inc r8
    test r10, r10
    jnz _argv_literal_quote
    test r11, r11
    jz _argv_toggle_quote
    cmp byte [r8], 34
    jne _argv_toggle_quote
    inc r8                  ; doubled quote inside a quoted argument
_argv_literal_quote:
    mov byte [r9], 34
    inc r9
    jmp _argv_scan
_argv_toggle_quote:
    xor r11, 1
    jmp _argv_scan
_argv_copy_slashes:
    test r10, r10
    jz _argv_after_copy
    mov byte [r9], 92
    inc r9
    dec r10
    jmp _argv_copy_slashes
_argv_after_copy:
    mov al, [r8]
    cmp al, 0
    je _argv_emit
    test r11, r11
    jnz _argv_take
    cmp al, 32
    je _argv_emit
    cmp al, 9
    je _argv_emit
_argv_take:
    mov [r9], al
    inc r8
    inc r9
    jmp _argv_scan
_argv_emit:
    mov [rbp-8], r8
    mov rcx, [rbp-24]
    mov rdx, r9
    sub rdx, rcx
    call _str_alloc
    mov rcx, [rbp-16]
    mov rdx, rax
    mov r8, 8
    call _arr_push
    jmp _argv_skip_ws
_argv_done:
    mov rax, [rbp-16]
    mov rsp, rbp
    pop rbp
    ret

; ── _read_file: read a whole file into a fresh mutable u8[] ──
; rcx = &path str
; returns: rax = &u8[] { data, len, cap }; empty on failure
_read_file:
    push rbp
    mov rbp, rsp
    sub rsp, 128
    mov [rbp-8], rcx       ; &path
    ; Reject interior NUL bytes before crossing the C-string boundary.
    mov rdx, [rcx]         ; path.data
    mov r8, [rcx+8]        ; path.len
    xor r9, r9
_read_file_path_scan:
    cmp r9, r8
    jge _read_file_path_ok
    cmp byte [rdx+r9], 0
    je _read_file_empty
    inc r9
    jmp _read_file_path_scan
_read_file_path_ok:
    ; CreateFileW accepts UTF-16, not the system ANSI code page.
    mov rcx, [rbp-8]
    call _os_utf8_path_wide
    test rax, rax
    jz _read_file_empty
    mov [rbp-64], rax
    mov rcx, rax
    mov edx, 0x80000000
    mov r8d, 1
    xor r9d, r9d
    mov dword [rsp+32], 3
    mov dword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    mov [rbp-16], rax      ; handle
    mov rcx, [rbp-64]
    call _os_raw_free
    mov rax, [rbp-16]
    cmp rax, -1
    je _read_file_empty
    ; size = GetFileSize(handle, NULL)
    mov rcx, rax
    xor edx, edx
    call GetFileSize
    mov [rbp-24], rax      ; size
    ; buf = _rt_alloc_noscan(size + 1)
    mov rcx, rax
    inc rcx
    call _rt_alloc_noscan
    mov [rbp-32], rax      ; buf
    ; ReadFile(handle, buf, size, &read, NULL)
    mov rcx, [rbp-16]
    mov rdx, [rbp-32]
    mov r8, [rbp-24]
    lea r9, [rbp-40]
    mov qword [rsp+32], 0
    call ReadFile
    mov [rbp-48], rax      ; ReadFile result
    ; CloseHandle(handle)
    mov rcx, [rbp-16]
    call CloseHandle
    xor edx, edx
    cmp qword [rbp-48], 0
    je _read_file_build_array
    mov edx, [rbp-40]
_read_file_build_array:
    mov [rbp-56], rdx      ; logical length; zero after a failed read
    mov rcx, 24
    call _rt_alloc
    mov rcx, rax
    mov rdx, [rbp-32]
    mov [rcx], rdx
    mov rdx, [rbp-56]
    mov [rcx+8], rdx
    mov [rcx+16], rdx
    mov rax, rcx
    jmp _read_file_done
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
; returns: rax = len on success, or -1 on failure
_write_file:
    push rbp
    mov rbp, rsp
    sub rsp, 112
    mov [rbp-8], rcx       ; &path
    mov [rbp-16], rdx      ; data
    mov [rbp-24], r8       ; len
    ; Reject interior NUL bytes before crossing the C-string boundary.
    mov rdx, [rcx]         ; path.data
    mov r8, [rcx+8]        ; path.len
    xor r9, r9
_write_file_path_scan:
    cmp r9, r8
    jge _write_file_path_ok
    cmp byte [rdx+r9], 0
    je _write_file_fail
    inc r9
    jmp _write_file_path_scan
_write_file_path_ok:
    ; CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL)
    mov rcx, [rbp-8]
    mov rcx, [rcx]
    mov edx, 0x40000000
    xor r8d, r8d
    xor r9d, r9d
    mov dword [rsp+32], 2
    mov dword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileA
    cmp rax, -1
    je _write_file_fail
    mov [rbp-32], rax      ; handle
    mov qword [rbp-48], 0  ; total written
_write_file_loop:
    mov rax, [rbp-48]
    cmp rax, [rbp-24]
    jge _write_file_close_success
    ; WriteFile(handle, data + total, min(remaining, 0x7fffffff), &written, NULL)
    mov rcx, [rbp-32]
    mov rdx, [rbp-16]
    add rdx, rax
    mov r8, [rbp-24]
    sub r8, rax
    cmp r8, 0x7fffffff
    jle _write_file_chunk_ready
    mov r8d, 0x7fffffff
_write_file_chunk_ready:
    lea r9, [rbp-40]
    mov qword [rsp+32], 0
    call WriteFile
    test eax, eax
    jz _write_file_close_fail
    mov eax, [rbp-40]
    test eax, eax
    jz _write_file_close_fail
    add [rbp-48], rax
    jmp _write_file_loop
_write_file_close_success:
    mov rcx, [rbp-32]
    call CloseHandle
    mov rax, [rbp-24]
    jmp _write_file_done
_write_file_close_fail:
    mov rcx, [rbp-32]
    call CloseHandle
_write_file_fail:
    mov rax, -1
_write_file_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_run: spawn executable at path (&str in rcx), wait, return exit code (or -1) ──
_os_run:
    push rbp
    mov rbp, rsp
    sub rsp, 256
    mov [rbp-8], rcx
    ; Reject interior NUL bytes.
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_os_run_scan:
    cmp r9, r8
    jge _os_run_zero
    cmp byte [rdx+r9], 0
    je _os_run_fail
    inc r9
    jmp _os_run_scan
_os_run_zero:
    ; Zero [rbp-160 .. rbp-16) = 18 qwords (STARTUPINFOA + PROCESS_INFORMATION + exit_code)
    lea r8, [rbp-160]
    xor r9, r9
_os_run_zero_loop:
    cmp r9, 18
    jge _os_run_spawn
    mov qword [r8+r9*8], 0
    inc r9
    jmp _os_run_zero_loop
_os_run_spawn:
    mov dword [rbp-160], 104        ; STARTUPINFOA.cb = 104
    mov rcx, [rbp-8]
    mov rcx, [rcx]                  ; lpApplicationName
    xor edx, edx                    ; lpCommandLine = NULL
    xor r8d, r8d                    ; lpProcessAttributes = NULL
    xor r9d, r9d                    ; lpThreadAttributes = NULL
    mov qword [rsp+32], 1           ; bInheritHandles = TRUE
    mov qword [rsp+40], 0           ; dwCreationFlags = 0
    mov qword [rsp+48], 0           ; lpEnvironment = NULL
    mov qword [rsp+56], 0           ; lpCurrentDirectory = NULL
    lea rax, [rbp-160]
    mov [rsp+64], rax               ; lpStartupInfo
    lea rax, [rbp-48]
    mov [rsp+72], rax               ; lpProcessInformation
    call CreateProcessA
    test eax, eax
    jz _os_run_fail
    mov rcx, [rbp-48]               ; hProcess
    mov rdx, -1                     ; INFINITE (0xFFFFFFFF)
    call WaitForSingleObject
    test eax, eax
    jnz _os_run_fail_close
    mov rcx, [rbp-48]               ; hProcess
    lea rdx, [rbp-16]               ; &exit_code
    call GetExitCodeProcess
    test eax, eax
    jz _os_run_fail_close
    mov rcx, [rbp-40]               ; hThread
    call CloseHandle
    mov rcx, [rbp-48]               ; hProcess
    call CloseHandle
    mov eax, [rbp-16]
    jmp _os_run_done
_os_run_fail_close:
    mov rcx, [rbp-40]
    call CloseHandle
    mov rcx, [rbp-48]
    call CloseHandle
_os_run_fail:
    mov rax, -1
_os_run_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_pid: return current process ID in rax ──
_os_pid:
    push rbp
    mov rbp, rsp
    sub rsp, 32
    call GetCurrentProcessId
    mov rsp, rbp
    pop rbp
    ret

; ── _os_remove: delete file at path (&str in rcx), return 0 on success or -1 ──
_os_remove:
    push rbp
    mov rbp, rsp
    sub rsp, 48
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
    mov rcx, [rcx]
    call DeleteFileA
    test eax, eax
    jz _os_remove_fail
    xor eax, eax
    jmp _os_remove_done
_os_remove_fail:
    mov rax, -1
_os_remove_done:
    mov rsp, rbp
    pop rbp
    ret

; ── _os_is_dir: return 1 if path (&str in rcx) is a directory, 0 otherwise ──
_os_is_dir:
    push rbp
    mov rbp, rsp
    sub rsp, 48
    mov [rbp-8], rcx
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_os_is_dir_scan:
    cmp r9, r8
    jge _os_is_dir_check
    cmp byte [rdx+r9], 0
    je _os_is_dir_no
    inc r9
    jmp _os_is_dir_scan
_os_is_dir_check:
    mov rcx, [rbp-8]
    mov rcx, [rcx]
    call GetFileAttributesA
    cmp eax, -1
    je _os_is_dir_no
    and eax, 16                     ; FILE_ATTRIBUTE_DIRECTORY
    test eax, eax
    jz _os_is_dir_no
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
    sub rsp, 96
    mov [rbp-8], rcx                ; &path str
    ; Allocate output str[] header
    mov rcx, 24
    call _rt_alloc
    mov [rbp-16], rax               ; out list
    ; Reject interior NUL
    mov rcx, [rbp-8]
    mov rdx, [rcx]
    mov r8, [rcx+8]
    xor r9, r9
_os_ld_scan:
    cmp r9, r8
    jge _os_ld_build_pat
    cmp byte [rdx+r9], 0
    je _os_ld_done
    inc r9
    jmp _os_ld_scan
_os_ld_build_pat:
    ; Build pattern: path + "\\*\0"
    mov rcx, r8
    add rcx, 3
    call _rt_alloc
    mov [rbp-24], rax               ; pattern buf
    mov rcx, [rbp-8]
    mov rdx, [rcx]                  ; src
    mov r8, [rcx+8]                 ; len
    xor r9, r9
_os_ld_copy:
    cmp r9, r8
    jge _os_ld_copy_end
    mov r10b, [rdx+r9]
    mov [rax+r9], r10b
    inc r9
    jmp _os_ld_copy
_os_ld_copy_end:
    mov byte [rax+r8], 92           ; '\\'
    mov byte [rax+r8+1], 42         ; '*'
    mov byte [rax+r8+2], 0
    ; Allocate WIN32_FIND_DATAA (320 bytes; cFileName at +44)
    mov rcx, 320
    call _rt_alloc
    mov [rbp-32], rax               ; find_data
    mov rcx, [rbp-24]
    mov rdx, rax
    call FindFirstFileA
    cmp rax, -1
    je _os_ld_done
    mov [rbp-40], rax               ; handle
_os_ld_loop:
    mov r8, [rbp-32]
    add r8, 44                      ; cFileName
    xor r9, r9
_os_ld_strlen:
    cmp byte [r8+r9], 0
    je _os_ld_check_dot
    inc r9
    jmp _os_ld_strlen
_os_ld_check_dot:
    cmp r9, 1
    jne _os_ld_check_dotdot
    cmp byte [r8], 46               ; '.'
    je _os_ld_next
_os_ld_check_dotdot:
    cmp r9, 2
    jne _os_ld_push
    cmp byte [r8], 46
    jne _os_ld_push
    cmp byte [r8+1], 46
    je _os_ld_next
_os_ld_push:
    mov rcx, r8
    mov rdx, r9
    call _str_alloc
    mov rcx, [rbp-16]
    mov rdx, rax
    mov r8, 8
    call _arr_push
_os_ld_next:
    mov rcx, [rbp-40]
    mov rdx, [rbp-32]
    call FindNextFileA
    test eax, eax
    jnz _os_ld_loop
    mov rcx, [rbp-40]
    call FindClose
_os_ld_done:
    mov rax, [rbp-16]
    mov rsp, rbp
    pop rbp
    ret
