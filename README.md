# PhyslibFrontier-meta

This is an experimental project related to the conversation here: 

https://leanprover.zulipchat.com/#narrow/channel/479953-Physlib/topic/PhyslibOracle.3F/with/644726317 


More details to come shortly.

## Server layout

```mermaid
flowchart TB
  askers([People with physics questions])
  voters([Voters])
  donors([Donors])
  providers([AI providers])

  subgraph arena["PhyslibArena server"]
    question["Suggested question<br/>is it valid physics?"]
    arenaReviewer["Arena reviewer<br/>approves questions"]
    goals["PhyslibArena database<br/>approved goals and votes"]
  end

  author["Author servers × N<br/>anyone can add one, personal AI keys"]

  subgraph core["Core server: hosts code, runs none"]
    changes["Pending changes<br/>refs/changes"]
    main["Main branch"]
  end

  subgraph reviewer["Trusted reviewer servers × N: identical, each run by a trusted person"]
    sandbox["Sandbox<br/>runs tests, no keys"]
    ai["AI reviewer<br/>code review and security check"]
    vault["Key vault<br/>donated keys and limits"]
    account["Certified reviewer account<br/>the only account that can vote"]
  end

  askers -- "A. suggest question" --> question
  question -- "B. review" --> arenaReviewer
  arenaReviewer -- "C. approve, add" --> goals
  voters -- "D. vote on interesting questions" --> goals
  goals -- "E. goals to work on" --> author

  donors -- "1. donate keys" --> vault
  author -- "2. personal keys" --> providers
  author -- "3. upload change" --> changes
  changes -- "4. fetch" --> sandbox
  sandbox -. "5. results and read-only text" .-> ai
  vault -- "6. donated key" --> ai
  ai -- "6. review request" --> providers
  sandbox -- "7. CI result" --> account
  ai -- "7. review and security verdicts" --> account
  account -- "8a. Verified (CI)" --> changes
  account -- "8b. Security-Check (AI)" --> changes
  account -- "8c. Code-Review (AI)" --> changes
  changes -- "9. merge when all three pass" --> main
  main -. "10. evidence a goal is solved" .-> goals

  classDef untrusted fill:#FAECE7,stroke:#993C1D,color:#712B13
  classDef trusted fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef neutral fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  class author,changes,sandbox,question untrusted
  class ai,vault,account,arenaReviewer trusted
  class donors,providers,main,askers,voters,goals neutral
  style core fill:none,stroke:#0F6E56
  style reviewer fill:none,stroke:#5F5E5A,stroke-dasharray:4 4
  style arena fill:none,stroke:#5F5E5A,stroke-dasharray:4 4
```