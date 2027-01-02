; Detect x86-64 SHA and AVX2 once during Qi program initialization.
; bit 0: SHA plus SSSE3 and SSE4.1 instructions required by the Qi SHA-NI backend.
; bit 1: AVX2, with CPU AVX/OSXSAVE and XCR0 XMM/YMM enabled.
; bit 2: AES-NI (CPUID leaf 1 ECX bit 25).
; bit 3: PCLMULQDQ (CPUID leaf 1 ECX bit 1).
; bit 4: AES + PCLMULQDQ + SSSE3 for bulk AES-GCM.
; bit 5: FMA + AVX2 + OSXSAVE + XCR0 XMM/YMM (CPUID leaf 1 ECX bit 12 + AVX2).
; Works with Qi's Windows-style internal ABI on both Windows and Linux.
_dp_detect_cpu_features:
    push rbx
    xor r11d, r11d
    xor eax, eax
    cpuid
    mov r9d, eax
    cmp eax, 1
    jl .done
    mov eax, 1
    cpuid
    mov r10d, ecx
    mov ecx, r10d
    and ecx, 33554432
    cmp ecx, 0
    je .aes_done
    or r11d, 4
.aes_done:
    mov ecx, r10d
    and ecx, 2
    cmp ecx, 0
    je .clmul_done
    or r11d, 8
.clmul_done:
    mov ecx, r10d
    and ecx, 33554946
    cmp ecx, 33554946
    jne .aesgcm_done
    or r11d, 16
.aesgcm_done:
    cmp r9d, 7
    jl .done
    mov eax, 7
    xor ecx, ecx
    cpuid
    mov ecx, r10d
    and ecx, 524800
    cmp ecx, 524800
    jne .sha_done
    mov ecx, ebx
    and ecx, 536870912
    cmp ecx, 0
    je .sha_done
    or r11d, 1
.sha_done:
    mov ecx, ebx
    and ecx, 32
    cmp ecx, 0
    je .done
    mov ecx, r10d
    and ecx, 402653184
    cmp ecx, 402653184
    jne .done
    xor ecx, ecx
    xgetbv
    and eax, 6
    cmp eax, 6
    jne .done
    or r11d, 2
    mov ecx, r10d
    and ecx, 4096
    cmp ecx, 0
    je .done
    or r11d, 32
.done:
    mov [_dp_cpu_features], r11
    pop rbx
    ret
