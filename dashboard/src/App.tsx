import { signOut } from "./auth";
import { Button } from "./Button";
import { ClaimPage } from "./ClaimPage";
import { ConfigurationPage, VersionPage } from "./ConfigurationPage";
import { EvaluationPage } from "./EvaluationPage";
import { useHandler } from "./handler";
import { useHash } from "./hooks";
import { ImprovementPage } from "./ImprovementPage";
import { Queue } from "./Queue";
import { Scoreboard } from "./Scoreboard";
import { SettingsPage } from "./SettingsPage";
import { SignedIn } from "./SignedIn";

function Page({ hash }: Readonly<{ hash: string }>) {
  const claim = /^#\/claims\/([\w-]+)$/.exec(hash);
  if (claim?.[1]) return <ClaimPage key={claim[1]} claimId={claim[1]} />;
  const evaluation = /^#\/evaluations\/(\d+)$/.exec(hash);
  if (evaluation?.[1])
    return <EvaluationPage key={evaluation[1]} runId={evaluation[1]} />;
  if (hash === "#/scoreboard") return <Scoreboard />;
  const version = /^#\/configuration\/(\d+)$/.exec(hash);
  if (version?.[1])
    return <VersionPage key={version[1]} version={version[1]} />;
  if (hash === "#/configuration") return <ConfigurationPage />;
  if (hash === "#/improvement") return <ImprovementPage />;
  if (hash === "#/settings") return <SettingsPage />;
  return <Queue />;
}

function WhoIsSignedIn() {
  const handler = useHandler();
  return (
    <p className="signed-in">
      <span>
        {handler.name}, {handler.role}
      </span>
      <Button kind="quiet" onClick={() => void signOut()}>
        Sign out
      </Button>
    </p>
  );
}

function ClaimsDesk() {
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
            aria-current={
              hash === "" || hash === "#/" || hash.startsWith("#/claims/")
                ? "page"
                : undefined
            }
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
            href="#/improvement"
            aria-current={hash === "#/improvement" ? "page" : undefined}
          >
            Improvement
          </a>
          <a
            href="#/configuration"
            aria-current={
              hash.startsWith("#/configuration") ? "page" : undefined
            }
          >
            Configuration
          </a>
          <a
            href="#/settings"
            aria-current={hash === "#/settings" ? "page" : undefined}
          >
            Settings
          </a>
        </nav>
        <WhoIsSignedIn />
      </header>
      <main>
        <Page hash={hash} />
      </main>
    </>
  );
}

export function App() {
  return (
    <SignedIn>
      <ClaimsDesk />
    </SignedIn>
  );
}
