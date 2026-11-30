import Link from "next/link";

export const metadata = { title: "How it works · OriginScan" };

export default function How() {
  return (
    <>
      <p className="label">How it works</p>
      <h1>Know who wrote it. Check it accordingly.</h1>
      <p className="muted" style={{ maxWidth: 680 }}>
        More code is now written with AI assistants. OriginScan reviews each pull request for security bugs and treats
        AI-written code as its own case, because it may need a different amount of checking than code written by a
        person.
      </p>

      <h2>Every pull request, in four steps</h2>
      <div className="flow">
        <div className="panel">
          <h3>A pull request is opened</h3>
          <p className="small muted">The GitHub bot starts automatically and finds every C/C++ function the pull request changes.</p>
        </div>
        <div className="panel">
          <h3>Who wrote each function?</h3>
          <p className="small muted">
            It reads the history of those lines. Commits marked “Co-authored-by: Copilot”, or made by known AI bots,
            count as <span className="chip c-ai">AI</span>; the rest as <span className="chip c-human">Human</span>.
          </p>
        </div>
        <div className="panel">
          <h3>Read a little, then more only if unsure</h3>
          <p className="small muted">
            An AI security model looks at the function three times. If all three answers agree, it stops. If not, it
            reads more of the surrounding code and asks again.
          </p>
        </div>
        <div className="panel">
          <h3>Report back</h3>
          <p className="small muted">
            It posts one comment on the pull request and sends the result to this dashboard: which functions look
            vulnerable, the type of bug (CWE), the line, and how sure it is.
          </p>
        </div>
      </div>

      <h2>The three amounts of code</h2>
      <div className="panel table-wrap" style={{ padding: 0 }}>
        <table>
          <thead><tr><th>Level</th><th>What the model sees</th><th>In plain words</th></tr></thead>
          <tbody>
            <tr><td><b>L1</b></td><td>Only the changed function</td><td>Look at one room</td></tr>
            <tr><td><b>L2</b></td><td>L1 plus the types, globals and helpers in the same file</td><td>Look at the whole floor</td></tr>
            <tr><td><b>L3</b></td><td>L2 plus the functions that call it or that it calls</td><td>Look at the connected rooms</td></tr>
          </tbody>
        </table>
      </div>

      <h2>Why it matters</h2>
      <div className="grid g2">
        <div className="panel">
          <h3>Cheaper</h3>
          <p className="small muted">
            Reading all connected code for every function is slow and expensive. Reading more only when the model is
            unsure keeps the cost down; each pull request page shows how much was saved.
          </p>
        </div>
        <div className="panel">
          <h3>Backed by a study</h3>
          <p className="small muted">
            The rules it uses (where to start, when to read more) come from an experiment on real security fixes, with
            the plan written down before any results. <Link href="/research">See the research →</Link>
          </p>
        </div>
      </div>
    </>
  );
}
