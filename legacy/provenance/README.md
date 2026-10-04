# Legacy provenance experiments

这里集中存放已经退出生产路径的旧溯源实现和实验材料：

- `audit.py`：从答案正文数字反查工具输出的数值级核验器。
- `placeholders.py`：把 `{{变量}}` 从沙箱命名空间代入答案正文的旧方案。
- `test_audit.py` / `test_placeholders.py`：对应旧方案的回归测试。
- `demo_provenance.py` / `verify_number_audit.py` / `spike_placeholder.py`：历史演示和可行性实验。

生产代码不再导入这些模块。当前溯源入口是 `backend/provenance.py`，它记录不可变的
`Execution -> Artifact -> Claim -> ClaimEvidence` 关系，并通过独立接口查询。

这些文件保留用于历史复盘，不应重新接回 `backend/agent.py` 的答案出口。
