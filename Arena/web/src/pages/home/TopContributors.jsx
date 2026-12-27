import { api } from "../../lib/api.js";
import { plural } from "../../lib/format.js";
import { useLoad } from "../../lib/useLoad.js";
import { useSticky } from "../../lib/useSticky.js";
import { ExternalLink } from "../../ui/links.jsx";

const REFRESH = 300_000;
const loadBoard = () => api("/api/leaderboard");

// One list: who did the most, with how many.
function Ranking({ id, title, what, people }) {
  return (
    <div className="top-list">
      <h3 id={id}>{title}</h3>
      {people.length ? (
        <ol aria-labelledby={id}>
          {people.map(({ login, count }) => (
            <li key={login}>
              <ExternalLink href={`https://github.com/${login}`}>@{login}</ExternalLink>
              <span>{plural(count, what)}</span>
            </li>
          ))}
        </ol>
      ) : <p className="top-none">No one yet.</p>}
    </div>
  );
}

// Who wrote the most changes that merged, and who did the most reviews, this week, this month or ever.
export default function TopContributors() {
  const { data } = useLoad("leaderboard", loadBoard, { every: REFRESH });
  const [chosen, choose] = useSticky("home.top-period", "week");
  const periods = data?.periods || [];
  const period = periods.find(({ name }) => name === chosen) || periods[0];
  return (
    <section className="landing-row" aria-labelledby="top-title">
      <div>
        <h2 id="top-title">Top contributors</h2>
        <p className="top-lead">Who wrote the changes that merged, and whose computer or reviewer key did the reviews.</p>
        {periods.length > 0 && (
          <div className="top-periods" role="group" aria-label="Period">
            {periods.map(({ name, label }) => (
              <button key={name} type="button" className="filter-chip" aria-pressed={period.name === name} onClick={() => choose(name)}>{label}</button>
            ))}
          </div>
        )}
      </div>
      <div className="top-lists">
        {period ? (
          <>
            <Ranking id="top-writing" title="Writing" what="change" people={period.writing} />
            <Ranking id="top-reviewing" title="Reviewing" what="review" people={period.reviewing} />
          </>
        ) : <p className="top-none">{data?.error || "Loading…"}</p>}
      </div>
    </section>
  );
}
