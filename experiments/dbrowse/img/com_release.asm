; Invoke COM IUnknown::Release(this) via vtable slot 2 (Win64 ABI).
com_release:
    sub rsp, 40
    mov rax, [rcx]
    mov rax, [rax + 16]
    call rax
    add rsp, 40
    ret
