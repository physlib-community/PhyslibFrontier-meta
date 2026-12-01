## Code for the reviewer servers

## Review process

Each reviewer server repeats this process for every pending change.
CI and the code review return either a go-ahead or feedback on what needs to change.
The security review returns only a verdict, with no feedback.

```mermaid
flowchart TB
  find["Find a commit<br/>pending change on the Core server"]
  update["Update the sandbox<br/>with the code in the commit"]

  subgraph ci["CI: runs in the sandbox"]
    build["Build the project"]
    scripts["Run every script in ./CI-scripts<br/>on the project"]
  end

  ciOK{"CI passes?"}
  ciFb["Feedback<br/>what failed and needs to change"]

  subgraph codeReview["AI code review"]
    handbook["Review the code against the<br/>contribution handbook in ./Physlib"]
    useful["Check it contributes usefully<br/>to the task being attempted"]
  end

  subgraph securityReview["AI security review"]
    sec["Look for security flaws<br/>and anything dangerous"]
  end

  crOK{"Code review<br/>approves?"}
  crGo["Go-ahead"]
  crFb["Feedback<br/>what needs to change"]

  secOK{"Safe?"}
  secGo["Pass"]
  secBlock["Block<br/>verdict only, no feedback"]

  find --> update --> build --> scripts --> ciOK
  ciOK -- no --> ciFb
  ciOK -- yes --> handbook --> useful --> crOK
  ciOK -- yes --> sec --> secOK
  crOK -- yes --> crGo
  crOK -- no --> crFb
  secOK -- yes --> secGo
  secOK -- no --> secBlock

  classDef untrusted fill:#FAECE7,stroke:#993C1D,color:#712B13
  classDef trusted fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef neutral fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  classDef go fill:#E1F5EE,stroke:#0F6E56,color:#085041,stroke-width:2px
  classDef stop fill:#FAECE7,stroke:#993C1D,color:#712B13,stroke-width:2px
  class update,build,scripts untrusted
  class handbook,useful,sec trusted
  class find,ciOK,crOK,secOK neutral
  class crGo,secGo go
  class ciFb,crFb,secBlock stop
  style ci fill:none,stroke:#993C1D,stroke-dasharray:4 4
  style codeReview fill:none,stroke:#0F6E56,stroke-dasharray:4 4
  style securityReview fill:none,stroke:#0F6E56,stroke-dasharray:4 4
```
