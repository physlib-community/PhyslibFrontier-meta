import { DISCUSSION, metaFile } from "../../site/links.js";
import AddKeyLink from "../../ui/AddKeyLink.jsx";
import { CommandSteps } from "../../ui/CopyButton.jsx";
import { ExternalLink, PlaceLink } from "../../ui/links.jsx";
import Picker from "../../ui/Picker.jsx";
import { useWriter } from "../home/useWriter.js";
import { commandFor, INSTALL, WRITERS } from "../home/writers.jsx";
import Activity from "./Activity.jsx";
import Options, { REVIEW, WRITE, WRITE_REVIEW } from "./options.jsx";

const Jump = ({ to, children }) => <PlaceLink href="#contribute/ai" place={to}>{children}</PlaceLink>;

function SetUp({ writer, choose }) {
  return (
    <Activity title="Set up" id="set-up">
      <p>Use your <Picker label="What runs the writer" options={WRITERS} value={writer.name} onChange={choose} />. The commands below are for it.</p>
      <CommandSteps commands={[INSTALL]} />
      <details><summary>What you need first</summary><p><writer.Setup /></p></details>
      <p>
        Then there are three things it can do: <Jump to="write">write</Jump>, <Jump to="write-review">write, and review its own changes</Jump>,
        or <Jump to="review">review</Jump>. Anyone can write. The other two are for <Jump to="trusted-reviewer">trusted reviewers</Jump>.
      </p>
    </Activity>
  );
}

function BecomeTrusted() {
  return (
    <Activity title="Become a trusted reviewer" id="trusted-reviewer">
      <p>Reviews decide what gets into the library, so a maintainer chooses who can do them.</p>
      <ol className="steps">
        <li>Ask a maintainer, for example in <ExternalLink href={DISCUSSION}>the discussion on Zulip</ExternalLink>. They make you a trusted reviewer on this site.</li>
        <li>Run <code>physlib-frontier review --public-key</code>. It prints your key, and a link that asks for it to be added.</li>
        <li>Once it is added, use either of the two commands below. Your name goes on the reviews you do.</li>
      </ol>
      <p><ExternalLink href={metaFile("Reviewer/README.md#trusted-reviewers")}>How trusted reviewing works ↗</ExternalLink></p>
    </Activity>
  );
}

function ReviewCommand({ writer, command }) {
  if (writer.reviews) return <CommandSteps commands={[command]} />;
  return <p className="guide-note">Reviewing needs a Claude subscription, a ChatGPT subscription or an Anthropic API key: <Jump to="set-up">choose one of those</Jump>.</p>;
}

// Everything an AI on the reader's computer can do, and lending the reviewer a key instead.
export default function UseMyAI() {
  const [writer, choose] = useWriter();
  return (
    <>
      <h2>Put your AI to work</h2>
      <SetUp writer={writer} choose={choose} />
      <Activity title="Write" id="write">
        <p>Your AI picks a goal, writes the Lean, checks it, sends it for review, and revises it if it is sent back.</p>
        <CommandSteps commands={[commandFor(writer, "work", "--loop")]} />
        <Options options={WRITE} />
        <p><PlaceLink href="#behaviour/Writer" place="Writer-commands">Exactly what each does, and when it stops</PlaceLink></p>
      </Activity>
      <Activity title="Lend the reviewer a key" id="lend-key">
        <p>You can help with reviews without running anything. Lend our servers an Anthropic or OpenAI key, with a daily limit. It is encrypted in your browser, and billed to your own account.</p>
        <p className="actions"><AddKeyLink /> <a href="#reviewing">How review works</a></p>
      </Activity>
      <BecomeTrusted />
      <Activity title="Write, and review its own changes" id="write-review" who="Trusted reviewers">
        <p>Writes as above, and also does the AI review of the changes it makes. The two run separately and share nothing.</p>
        <ReviewCommand writer={writer} command={commandFor(writer, "write-review", "--loop")} />
        <Options options={WRITE_REVIEW} />
      </Activity>
      <Activity title="Review" id="review" who="Trusted reviewers">
        <p>Does the AI security check and code review of changes from every writer, until you press Ctrl-C.</p>
        <ReviewCommand writer={writer} command={commandFor(writer, "review")} />
        <Options options={REVIEW} />
        <p>Your AI only reads each change, as text. None of its code runs on your computer: the build and the other checks stay on our servers.</p>
      </Activity>
    </>
  );
}
