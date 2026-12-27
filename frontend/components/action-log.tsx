import type { Hand } from "@/lib/api";
import { describeAction, STREET_NAMES } from "@/lib/format";
import { isForced, type Replay } from "@/lib/replay";

interface Props {
  hand: Hand;
  replay: Replay;
  index: number;
  onSelect: (index: number) => void;
}

export function ActionLog({ hand, replay, index, onSelect }: Props) {
  const heroId = hand.players.find((player) => player.is_hero)?.player_id;
  const played = hand.actions
    .map((action, rank) => ({ action, frame: replay.actionFrames[rank] }))
    .filter(({ action }) => !isForced(action));
  const streets = [...new Set(played.map(({ action }) => action.street))];
  return (
    <ol className="action-log">
      {streets.map((street) => (
        <li key={street}>
          <h3>{STREET_NAMES[street]}</h3>
          <div>
            {played
              .filter(({ action }) => action.street === street)
              .map(({ action, frame }) => (
                <button
                  key={frame}
                  type="button"
                  className={action.player_id === heroId ? "hero" : undefined}
                  aria-current={frame === index ? "step" : undefined}
                  onClick={() => onSelect(frame)}
                >
                  {action.player_id === heroId ? "Toi" : action.pseudo} : {describeAction(action)}
                </button>
              ))}
          </div>
        </li>
      ))}
    </ol>
  );
}
