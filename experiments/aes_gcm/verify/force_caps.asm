force_aes_caps:
    mov [_dp_cpu_features], rcx
    ret

read_aes_caps:
    mov rax, [_dp_cpu_features]
    ret
