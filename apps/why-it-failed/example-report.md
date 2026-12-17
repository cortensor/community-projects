### 0x6410b9f3... block 3378838

- **What failed:** end2\(uint256,uint256,bool\) on SessionQueue (inferred) sent by 0x17b99dfeb5bb53471c8ab46a7a965da601213607
- **Revert:** The task is already ended (from explorer)
- **Cause:** wrong_state (R09-wrong-state). Transaction 0x6410b9f327b5ba01c7f14b040e0ba21e73c6a3ee1d979445f16e8fca3ef21976 reverted at block 3378838 when calling SessionQueue.end2\(sessionId=172, taskId=2378, forceEnd=true\) with reason 'The task is already ended'.
- **Who must act:** sender 0x17b99dfeb5bb53471c8ab46a7a965da601213607
- **What to do:** Check the on-chain task state prior to sending \`end2\` calls to avoid attempting to end tasks that are already concluded. Update off-chain queue workers / client UI to filter out redundant task completion triggers.
- **State check:** confirmed_at_block
- **Written by:** model (gemini: gemini-3.6-flash, 562.4 s)
- **Where it started:** CALL to SessionQueue \(inferred\) \(end2\): The task is already ended
- **Arguments:** sessionId=172, taskId=2378, forceEnd=True
- **Tool calls:** pipeline:blockchain.inspect/transaction, pipeline:blockchain.inspect/receipt, pipeline:blockchain.debug/decode\_calldata, pipeline:blockchain.debug/simulate\_call \(reverted on replay\), model:blockchain.inspect/receipt
- **Explorer:** https://explorer.cortensor.network/tx/0x6410b9f327b5ba01c7f14b040e0ba21e73c6a3ee1d979445f16e8fca3ef21976
