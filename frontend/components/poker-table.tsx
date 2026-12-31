import type { CSSProperties } from "react";
import type { TableHand } from "@/lib/api";
import { describeAction, STREET_NAMES } from "@/lib/format";
import type { Frame } from "@/lib/replay";
import { Card, Cards, HiddenCards } from "./cards";
import { useMoney } from "./money";

interface Props {
  hand: TableHand;
  frame: Frame;
  selectedId: number;
  onSelect: (playerId: number) => void;
}

export function PokerTable({ hand, frame, selectedId, onSelect }: Props) {
  const { amount } = useMoney();
  // Le héros est toujours en bas ; les autres suivent dans le sens des aiguilles d'une montre.
  const bottom = (hand.players.find((player) => player.is_hero) ?? hand.players[0]).seat;
  return (
    <div className="poker-table">
      <div className="felt">
        <div className="table-center">
          <span className="street">{frame.end ? "Fin de la main" : STREET_NAMES[frame.street]}</span>
          <span className="board">
            {frame.board.map((card) => (
              <Card key={card} card={card} />
            ))}
          </span>
          <span className="pot">Pot {amount(frame.pot)}</span>
        </div>
      </div>
      {hand.players.map((player) => {
        const seat = frame.seats[player.player_id];
        const turn = (player.seat - bottom + hand.max_seats) % hand.max_seats;
        const angle = Math.PI / 2 + (turn * 2 * Math.PI) / hand.max_seats;
        const position = { "--x": Math.cos(angle), "--y": Math.sin(angle) } as CSSProperties;
        const acted = frame.action?.player_id === player.player_id ? frame.action : null;
        const visible = player.cards && (player.is_hero || (frame.end && !seat.folded));
        const won = frame.end && player.result_bb > 0;
        const classes = [
          "seat",
          seat.folded && "folded",
          frame.toAct === player.player_id && "to-act",
          player.player_id === selectedId && "selected",
          won && "winner",
        ];
        return (
          <div key={player.player_id} style={position}>
            <button
              type="button"
              className={classes.filter(Boolean).join(" ")}
              onClick={() => onSelect(player.player_id)}
              title={`Voir le profil de ${player.pseudo}`}
            >
              <span className="seat-cards">
                {visible ? <Cards cards={player.cards!} /> : !seat.folded && <HiddenCards />}
              </span>
              <span className="seat-name">{player.is_hero ? "Toi" : player.pseudo}</span>
              <span className="seat-info">
                <b>{player.position}</b> {amount(seat.stack)}
              </span>
              {player.seat === hand.button_seat && (
                <span className="dealer" title="Bouton">
                  D
                </span>
              )}
              {acted && <span className="seat-action">{describeAction(acted, amount)}</span>}
              {won && <span className="seat-action">gagne la main</span>}
            </button>
            {seat.bet > 0 && <span className="bet">{amount(seat.bet)}</span>}
          </div>
        );
      })}
    </div>
  );
}
