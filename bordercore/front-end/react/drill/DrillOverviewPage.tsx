import React, { useCallback, useEffect, useState } from "react";
import RingDefs from "./components/RingDefs";
import Sidebar from "./components/Sidebar";
import ActionCard from "./components/ActionCard";
import ProgressCard from "./components/ProgressCard";
import ScheduleStrip from "./components/ScheduleStrip";
import TagsNeedingReview from "./components/TagsNeedingReview";
import PinnedTagsCard from "./components/PinnedTagsCard";
import FeaturedTagCard from "./components/FeaturedTagCard";
import MutedTagsCard from "./components/MutedTagsCard";
import StudyModal from "./components/StudyModal";
import type { DrillPayload } from "./types";
import { pluralize } from "./utils";
import VisualizerSlot from "../visualizers/VisualizerSlot";

const VALID_METHODS = new Set(["all", "favorites", "recent", "tag", "random", "keyword"]);
function normalizedScope(key: string): string {
  if (key === "review") return "all"; // sidebar "review" maps to method=all + filter=review
  return VALID_METHODS.has(key) ? key : "all";
}

interface Props {
  payload: DrillPayload;
}

export default function DrillOverviewPage({ payload }: Props) {
  const [activeScope, setActiveScope] = useState<string>(
    payload.initialStudyTag ? "tag" : (payload.session?.type ?? "all")
  );
  const [studyOpen, setStudyOpen] = useState(Boolean(payload.initialStudyTag));

  const startStudy = useCallback(() => {
    setStudyOpen(true);
  }, []);

  const newQuestion = useCallback(() => {
    window.location.href = payload.urls.drillAdd;
  }, [payload.urls.drillAdd]);

  // Bare-letter shortcuts, matching the /node/ landing page. Plain keys rather
  // than a modifier chord because Ctrl-N and Cmd-N are reserved by the browser
  // for "new window" and can't be intercepted. Documented in the topbar help
  // popup via this page's {% block help_page %}, not as on-screen hints.
  useEffect(() => {
    const isEditable = (el: EventTarget | null) => {
      if (!(el instanceof HTMLElement)) return false;
      const tag = el.tagName;
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
    };
    const handler = (e: KeyboardEvent) => {
      if (studyOpen || isEditable(e.target)) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const key = e.key.toLowerCase();
      if (key === "n") {
        e.preventDefault();
        newQuestion();
      } else if (key === "s") {
        e.preventDefault();
        startStudy();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [studyOpen, newQuestion, startStudy]);

  const overdueDays = payload.schedule.filter(d => d.state === "over").length;

  const today = new Date();
  const monday = new Date(today);
  // Sunday getDay() is 0; shift back 6 days to reach the prior Monday. Other
  // days are `today.getDate() - today.getDay() + 1` for the current week's Monday.
  const mondayOffset = today.getDay() === 0 ? -6 : 1 - today.getDay();
  monday.setDate(today.getDate() + mondayOffset);
  const weekLabel = `week of ${monday
    .toLocaleString("en", { month: "short" })
    .toLowerCase()} ${monday.getDate()}`;

  return (
    <div className="drill-shell">
      <RingDefs />
      <div className="drill-viz">
        <VisualizerSlot />
      </div>
      <div className="drill-page-head">
        <h1>
          <span className="bc-page-title">Drill</span>{" "}
          <span className="dim">— spaced-repetition overview</span>
        </h1>
        <p>
          Review your overdue tags, drill on a category, or start a global session. Intervals
          advance on <code>easy</code>/<code>good</code> and step back on <code>hard</code>.
        </p>
      </div>
      <Sidebar payload={payload} activeScope={activeScope} onSelectScope={setActiveScope} />
      <main className="drill-main">
        <div className="drill-hero">
          <ActionCard
            streak={payload.streak}
            session={payload.session}
            urls={payload.urls}
            onStudy={startStudy}
            onNewQuestion={newQuestion}
          />
          <ProgressCard
            label="total progress"
            meta={`${payload.totalProgress.total} ${pluralize("question", payload.totalProgress.total)}`}
            data={payload.totalProgress}
            variant="purple"
            desc="Portion of your library not currently needing review."
            split={[
              { k: "today", v: `${payload.totalProgress.reviewedToday}q` },
              { k: "7d", v: `${payload.totalProgress.reviewedWeek}q` },
            ]}
          />
          <ProgressCard
            label="favorites progress"
            meta={`${payload.favoritesProgress.total} starred`}
            data={payload.favoritesProgress}
            variant="cyan"
            desc="Portion of your starred questions currently on schedule."
            split={[
              { k: "due", v: `${payload.favoritesProgress.remaining}q` },
              {
                k: "done",
                v: `${payload.favoritesProgress.total - payload.favoritesProgress.remaining}q`,
              },
            ]}
          />
        </div>

        <ScheduleStrip days={payload.schedule} overdueDays={overdueDays} weekLabel={weekLabel} />

        <div className="drill-body-grid">
          <TagsNeedingReview tags={payload.tagsNeedingReview} />
          <div className="drill-side-stack">
            <PinnedTagsCard urls={payload.urls} />
            {payload.featured && (
              <FeaturedTagCard
                initial={payload.featured}
                tagSearchUrl={payload.urls.tagSearch}
                featuredTagInfoUrl={payload.urls.featuredTagInfo}
              />
            )}
            <MutedTagsCard urls={payload.urls} />
          </div>
        </div>
      </main>
      <StudyModal
        open={studyOpen}
        initialMethod={normalizedScope(activeScope)}
        initialTags={payload.initialStudyTag ? [payload.initialStudyTag] : undefined}
        startStudySessionUrl={payload.urls.startStudySession}
        tagSearchUrl={payload.urls.tagSearch}
        onClose={() => setStudyOpen(false)}
      />
    </div>
  );
}
