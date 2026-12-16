import type { Recipe, Round, SettingsInForce, VersionSummary } from "./api";
import { usePolling } from "./hooks";
import { Loading, NotResponding } from "./Notice";
import { PageHeader } from "./PageHeader";
import { ProposalPanel } from "./ProposalPanel";
import { RoundPanel } from "./RoundPanel";
import { Decisions, Recipes, Rounds } from "./RoundsSoFar";
import { VersionChart } from "./VersionChart";

const REFRESH_MS = 3000;
const SLOW_REFRESH_MS = 10_000;

function HowVersionsDid() {
  const versions = usePolling<VersionSummary[]>(
    "/api/configurations",
    SLOW_REFRESH_MS,
  );
  const settings = usePolling<SettingsInForce>(
    "/api/settings",
    SLOW_REFRESH_MS,
  );
  if (versions.data === undefined || settings.data === undefined) return null;
  return (
    <VersionChart
      versions={versions.data}
      objectives={settings.data.settings.objectives}
    />
  );
}

export function ImprovementPage() {
  const { data, failed, refresh } = usePolling<Round[]>(
    "/api/rounds",
    REFRESH_MS,
  );
  const recipes = usePolling<Recipe[]>("/api/recipes", SLOW_REFRESH_MS);
  const newest = data?.[0];
  const waiting =
    newest?.stage === "change_waiting" || newest?.stage === "recipe_waiting";
  return (
    <>
      <PageHeader title="Improvement">
        The improver studies the claim agent&apos;s mistakes and proposes a
        better version, one round at a time. A handler approves every change.
      </PageHeader>
      {failed && <NotResponding />}
      {data === undefined ? (
        !failed && <Loading what="the rounds" />
      ) : (
        <>
          <RoundPanel round={newest} refresh={refresh} />
          {newest && waiting && (
            <ProposalPanel
              key={`${String(newest.round_id)} ${newest.stage} ${String(newest.decisions.length)}`}
              round={newest}
              refresh={refresh}
            />
          )}
          <HowVersionsDid />
          <Rounds rounds={data} />
          <Decisions rounds={data} />
          {recipes.data && <Recipes recipes={recipes.data} />}
        </>
      )}
    </>
  );
}
