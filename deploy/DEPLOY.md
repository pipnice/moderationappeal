# Deploy runbook — ModerationAppeal

> 状态：**尚未部署**。本文是部署步骤与安全边界，执行前先确认当次任务确实要求部署。

## 安全边界

- 只用**临时/专用部署账户**，不用任何持有真实资产的账户或私钥。
- Studionet 上的是模拟测试 GEN（`sim_fundAccount` 注资），**不涉及用户真实资产**，也不需要从用户钱包转任何币。
- 合约本身不 payable、不托管、不转移资产：部署和调用只消耗网络费用（Studionet 为模拟值）。
- 永不分享助记词/私钥；CLI keystore 密码由执行部署的人本地设置。
- 任何涉及主网 gas 或 ETH/GEN/USDC 等真实资产费用的操作，必须先得到用户明确确认，不能自行支付。

## Studionet（托管演示，状态临时、可能重置）

```bash
# 0. 本地检查
python3 -m py_compile contracts/moderationappeal.py
pip install genvm-linter genlayer-test pytest
genvm-lint check contracts/moderationappeal.py
pytest tests/ -v

# 1. CLI 与网络（签名前核对 RPC / chainId）
npm install -g genlayer
genlayer network set studionet
genlayer network info        # Studionet RPC https://studio.genlayer.com/api, chainId 61999

# 2. 临时部署账户（加密 keystore，--name 必填）
genlayer account create --name moderationappeal-deployer
genlayer account             # 记下地址

# 3. 给临时账户注资模拟 GEN（文档记载的 sim_fundAccount；Studio UI 水龙头只给浏览器账户）
curl -s https://studio.genlayer.com/api -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"sim_fundAccount","params":["<ADDRESS>",100000000000000000000]}'

# 4. 部署（无构造参数）
genlayer deploy --contract contracts/moderationappeal.py
```

部署后记录：部署交易哈希、合约地址，并确认交易 **finalized 且执行成功（`FINISHED_WITH_RETURN`）** 再使用地址——只拿到交易哈希不等于部署成功。把地址回填到 `README.md`「当前部署」与 `SUBMISSION.md` 的占位符。

## 部署后冒烟验证（Studionet）

用临时账户跑通一轮完整状态机，并保存每步交易哈希作为演示证据：

1. `submit_case("https://example.com/…", "No spam. No impersonation.")` → status `pending`
2. `review(case_id)` → status `reviewed`，`get_case` 能读到 verdict/reason/evidence_excerpt/evidence_hash
3. `appeal(case_id, "https://example.com/…context", "补充说明")` → status `appealed`
4. `review(case_id)` → status `reviewed`（appeals=1）
5. 再 `appeal(...)` + `review(...)` → status `final`；之后 `appeal`/`review` 应 revert

注意：Studionet 状态为临时托管环境，可能重置；正式提交前如地址失效，按上方步骤重新部署并更新占位符。演示内容请用公开可抓取的页面，登录墙/强反爬页面会判 `unclear`。

## Testnet Clarke（可选，持久化测试网）

```bash
genlayer network set testnet-clarke
genlayer network info   # 核对 chainId 4221 + AddressManager 0xA79dA7c238905fD0F10298cD579B0733ad1B1d0E
# 临时账户从 https://testnet-faucet.genlayer.foundation 领测试币
genlayer deploy --contract contracts/moderationappeal.py
```

Caveat（官方文档，2026-12-24 核查）：Clarke 的 GenLayer 节点 RPC 读取（`gen_call`）尚未公开，链下读案件状态在 Clarke 上可能不可用；公开演示优先 Studionet。
