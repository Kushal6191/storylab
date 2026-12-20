# StoryLab

**Collaborative fiction with an approval step for royalties**  
Kushal Swaraj Ankush · Tufts University · MS in Engineering Management

A writer can contribute two of the four sentences in a story. Another writer might supply the ending and edit the whole piece. Should the first writer automatically get half of every sale?

I built StoryLab to make that question explicit. I use accepted sentences to propose an initial split. Each credited writer can approve the exact percentages or explain why they disagree. The edition stays open for negotiation until everybody agrees.

## Run the demo

From the repository root, with Python 3.11 or later, run

```sh
python3 service.py --demo
```

Open [127.0.0.1:8765](http://127.0.0.1:8765) and choose **@mina**. The server uses only the Python standard library. There is no frontend build or blockchain setup. Use `--port 9000` if 8765 is busy.

| Story | What to try |
| --- | --- |
| The Lighthouse Keeper | Inspect the first dispute, compare both proposals and download the approved edition. |
| A Map of Rain | Sign in as Iris, dispute the split and give a reason. Return as Mina to propose 40%, 25%, 35%. Approve separately as Mina, Theo and Iris. |
| The Night Train | Add a sentence or vote for someone else's. Switch writers to reach three votes. |

The demo writers are `mina`, `theo`, `iris`, `finn` and `ada`. Their shared demo password is `paperboats`. Their example addresses are placeholders. Demo mode ignores the regular database and disables Sepolia. The seed runs once through the application API. Restarting preserves changes. For a fresh demo, stop the server and move `data/demo.sqlite3` aside. Running `python3 seed.py` separately also prepares the demo.

For an empty local collection, use `python3 service.py --serve`. Register and set a unique, nonzero Ethereum payout address before creating a story or adding an entry. I lock this address after the first save. Voting does not require a wallet. At least four accounts are needed for a winning line.

## What I built

I kept the original Python JSON service, SQLite data model, password and token handling, and Sepolia verifier. I added a browser client, versioned split proposals, an audit trail and a matching marketplace contract.

```mermaid
flowchart TD
    A[Browser] -->|HTML, CSS, JS and JSON| B[service.py]
    B --> C[StoryLab workflows]
    D[Demo seed] --> C
    C -->|Transactions| E[(SQLite)]
    C -->|Final JSON| F[Edition and SHA-256 manifest]
    C -->|Optional reads| G[chain.py]
    G -->|Finalized block| H[Sepolia marketplace]
    F -->|Manual listing| I[Publisher wallet]
    I --> H
    J[Buyer and author wallets] -->|Purchase or withdraw| H
```

### From ballot to agreement

1. Each account can submit one single-line entry and cast one vote per round. Writers cannot vote for themselves. The third vote for an entry accepts it and closes that ballot.
2. On the fourth win I close writing, group the accepted lines by author and create revision 1. Each line is worth 2,500 basis points. Two lines for Mina and one each for Theo and Iris give them 50%, 25% and 25%.
3. Each credited writer has one decision per revision. A dispute requires a reason. The creator can revise even if they have no accepted line. Only accepted writers vote on royalties.
4. A revision must keep exactly the same authors. Every weight must be a positive integer and together they must total 10,000 basis points. Previous responses stay in the audit log. The new revision starts with none. A stale browser cannot approve a different revision accidentally.
5. The last approval creates a compact, sorted UTF-8 JSON export and its SHA-256 manifest in the same transaction. The export includes a random edition ID, revision, prompt, title, ordered lines, price in wei, author addresses and approved weights. The exact exported bytes matter when recomputing the digest.

During writing, signed-in writers see the draft. During review, only the creator and accepted authors can read the full text and see dispute reasons. After finalization, verified buyers can also read and export the edition. The creator and contributors retain access. Public credit here means credit visible to signed-in accounts.

## Design decisions and limits

- **Concurrency.** I serialize writes with SQLite `BEGIN IMMEDIATE`. Unique indexes enforce one winner per round and one response per author per revision. Reads use a consistent snapshot. SQLite suits a small local writing room.
- **Attribution.** I count accepted sentences because the group can reproduce that count easily. Editing, research and uneven effort can change the negotiated split. A creator cannot force a disputed proposal through. A missing contributor or a divided ballot can stall progress.
- **Trust.** The app records decisions under authenticated accounts. A database administrator could alter records. A manifest identifies a particular export. It cannot establish legal copyright, prove wallet control or prevent someone copying a draft.
- **Local scope.** I use salted PBKDF2-HMAC-SHA256 with 600,000 iterations and store hashes of 12-hour session tokens. The browser keeps the bearer token in session storage. The server binds to loopback. I would add HTTPS, rate limits, abuse controls and an account recovery policy before an internet deployment.
- **Existing data.** Normal mode defaults to `data/storylab.sqlite3`. Set `STORYLAB_DB` to a copy of an existing database to use it. The new tables are additive. Already sealed v1 editions keep their original hashes and count weights. The new contract expects v2 basis points. I do not retroactively invent approvals for old editions.

## Optional Sepolia workflow

I separated account approval from signing transactions. Signing happens in an external wallet. Use only test ETH. This contract has not been independently audited.

1. Deploy `contracts/StoryMarketplace.sol` on Sepolia with the publishing wallet. Its deployer is the only account allowed to list. Replace both placeholders with your own values and start regular mode.

   ```sh
   export STORYLAB_SEPOLIA_RPC='https://your-sepolia-provider.example'
   export STORYLAB_MARKETPLACE='0xYourDeployedContractAddress'
   python3 service.py --serve
   ```

2. Replace both placeholders with your own values before running. Without both settings, orders and verification are disabled. Do not commit RPC credentials or private keys.
3. Finalize an edition. Check the downloaded JSON against the displayed manifest. From the publisher wallet call `list(manifest, price_wei, authors, weights)` using the 0x-prefixed hash and the exact array order from the export. The contract trusts the publisher to have checked consent.
4. As a different account, open the edition and choose **Get purchase details**. In a wallet call `purchase(manifest, buyerKey)` with the exact price in wei. The server associates one random 32-byte buyer key with each account and edition. Anyone can pay for that key. It grants access to the associated account.
5. After finality, choose **Verify finalized purchase**. I check chain ID 11155111, then read `terms(bytes32)` and `purchased(bytes32,bytes32)` at the same finalized block. A matching listing and purchase unlock the edition. Verified access is cached in SQLite.
6. Each writer calls `withdraw()` from their payout address to collect their `claimable` balance. I round each allocation down to whole wei and credit leftover wei to the first author in reading order. At very low prices a small share can round to zero.

For the terms digest I hash the price as a 32-byte word. For each author I hash the previous digest, left-padded address and weight together using SHA-256. The contract uses standard ABI encoding for these fixed-size fields. This follows `chain.edition_terms`.

## Tests

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The Python suite uses temporary SQLite databases and mocked RPC replies. It covers authentication, wallet gating, competing votes, closed rounds, invalid proposals, dispute history, stale approvals, concurrent decisions, export hashes, access control and the local HTTP server.

With Foundry installed, run `forge test -vv` from the same folder. The tests use the built-in cheatcode interface without external Solidity libraries. They cover listing permissions, bad inputs, payment conservation, withdrawals and a recipient that refuses payment. The included GitHub Actions workflow also checks JavaScript syntax.

## Screenshots

**Royalty agreement and audit log** (The Lighthouse Keeper, finalized after one dispute and a revision)

![Royalty agreement](docs/screenshots/royalty-agreement.png)

| Sign in | Story collection | Writing and voting |
| --- | --- | --- |
| ![Sign in](docs/screenshots/sign-in.png) | ![Stories](docs/screenshots/stories.png) | ![Writing and voting](docs/screenshots/writing-and-voting.png) |

## What I would build next

I would let contributors sign the exact proposed terms with their wallets and verify those signatures in the contract. I would also add a defined procedure for tied ballots, a reminder flow for unanswered proposals and a printable agreement that includes the complete history.

## License

[MIT](LICENSE) · © 2026 Kushal Swaraj Ankush
