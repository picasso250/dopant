force_caps:
    mov [_dp_cpu_features], rcx
    ret

read_caps:
    mov rax, [_dp_cpu_features]
    ret