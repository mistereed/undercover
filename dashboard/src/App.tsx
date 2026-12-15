import { ClaimPage } from "./ClaimPage";
import { EvaluationPage } from "./EvaluationPage";
import { useHash } from "./hooks";
import { Instructions } from "./Instructions";
import { Queue } from "./Queue";
import { Scoreboard } from "./Scoreboard";

function Page({ hash }: Readonly<{ hash: string }>) {
  const claim = /^#\/claims\/([\w-]+)$/.exec(hash);
  if (claim?.[1]) return <ClaimPage key={claim[1]} claimId={claim[1]} />;
  const evaluation = /^#\/evaluations\/(\d+)$/.exec(hash);
  if (evaluation?.[1])
    return <EvaluationPage key={evaluation[1]} runId={evaluation[1]} />;
  if (hash === "#/scoreboard") return <Scoreboard />;
  if (hash === "#/instructions") return <Instructions />;
  return <Queue />;
}

export function App() {
  const hash = useHash();

  return (
    <>
      <header className="masthead">
        <div>
          <h1>UnderCover</h1>
          <p className="tagline">Claims desk</p>
        </div>
        <nav aria-label="Main">
          <a
            href="#/"
            aria-current={hash === "" || hash === "#/" ? "page" : undefined}
          >
            Queue
          </a>
          <a
            href="#/scoreboard"
            aria-current={
              hash === "#/scoreboard" || hash.startsWith("#/evaluations/")
                ? "page"
                : undefined
            }
          >
            Scoreboard
          </a>
          <a
            href="#/instructions"
            aria-current={hash === "#/instructions" ? "page" : undefined}
          >
            Agent instructions
          </a>
        </nav>
      </header>
      <main>
        <Page hash={hash} />
      </main>
    </>
  );
}
