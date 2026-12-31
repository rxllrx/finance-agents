"use client";

import { useState } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { FilingAgentConversationTurn } from "@/types/filingAgent";

import FilingAgentResult from "./FilingAgentResult";

import { ChevronDown, ChevronRight } from "lucide-react";

type FilingAgentEarlierTurnsProps = {
  // The finished turns before the one in the answer card, in the order they were asked.
  turns: FilingAgentConversationTurn[];
};

const FilingAgentEarlierTurns = ({ turns }: FilingAgentEarlierTurnsProps) => {
  // The position of the opened turn; one turn can be open at a time.
  const [openTurnIndex, setOpenTurnIndex] = useState<number | null>(null);

  if (turns.length === 0) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Earlier in this conversation</CardTitle>
      </CardHeader>
      <CardContent>
        <ol className="divide-y">
          {turns.map((turn, index) => {
            const isOpen = openTurnIndex === index;
            const contentIdentifier = `filing-agent-earlier-turn-${index}`;
            const firstAnswerLine = turn.result.answer.split("\n")[0];
            return (
              // The turns never change order and none is removed, so the position is a stable key.
              <li key={index} className="py-3 first:pt-0 last:pb-0">
                <button
                  type="button"
                  className="flex w-full items-start gap-2 rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  aria-expanded={isOpen}
                  aria-controls={contentIdentifier}
                  onClick={() => setOpenTurnIndex(isOpen ? null : index)}
                >
                  {isOpen ? (
                    <ChevronDown
                      className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                      aria-hidden="true"
                    />
                  ) : (
                    <ChevronRight
                      className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                      aria-hidden="true"
                    />
                  )}
                  <span className="min-w-0 flex-1 space-y-1">
                    <span className="block text-sm font-medium break-words">
                      {index + 1}. {turn.question}
                    </span>
                    {!isOpen && (
                      <span className="block truncate text-sm text-muted-foreground">
                        {firstAnswerLine}
                      </span>
                    )}
                  </span>
                </button>
                {isOpen && (
                  <div
                    id={contentIdentifier}
                    className="mt-4 space-y-4 pl-6 animate-in fade-in duration-200 motion-reduce:animate-none"
                  >
                    <FilingAgentResult
                      question={turn.question}
                      filingAgentResult={turn.result}
                    />
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      </CardContent>
    </Card>
  );
};

export default FilingAgentEarlierTurns;
