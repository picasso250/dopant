asm_root:
    sub rsp, 40
    call $dp$asm_only_target
    add rsp, 40
    ret
asm_data_root:
    sub rsp, 40
    mov rax, [root_table]
    call rax
    add rsp, 40
    ret
section .data
root_table:
    dq $dp$data_only_target
section .text
