"use client";

import { useEffect, useRef, useReducer, useState } from "react";

import { getSavedFilingAgentRun, getStreaming } from "@/api/filingAgent";
import FilingAgentAnswer from "@/components/filing-agent/FilingAgentAnswer";
import FilingAgentHistory from "@/components/filing-agent/FilingAgentHistory";
import FilingAgentQuestionForm from "@/components/filing-agent/FilingAgentQuestionForm";
import type {
  FilingAgentRunResponse,
  FilingAgentRunStatus,
  FilingAgentRunStep,
  FilingAgentStreamEvent,
} from "@/types/filingAgent";

// What the answer card was last asked to show: a new question (runIdentifier is null)
// or a saved run. Kept so Retry can repeat the same request.
type FilingAgentRequest = {
  question: string;
  runIdentifier: number | null;
};

// What the answer card is showing. The steps fill in one by one while a question runs.
type FilingAgentRunState = {
  status: FilingAgentRunStatus;
  steps: FilingAgentRunStep[];
  result: FilingAgentRunResponse | null;
  errorMessage: string | null;
};

const initialFilingAgentRunState: FilingAgentRunState = {
  status: "idle",
  steps: [],
  result: null,
  errorMessage: null,
};

// What can happen to a run. The type field tells the five shapes apart.
type FilingAgentRunAction =
  | { type: "started" }
  | { type: "stepReceived"; step: FilingAgentRunStep }
  | { type: "finished"; result: FilingAgentRunResponse }
  | { type: "stopped" }
  | { type: "failed"; errorMessage: string };

// Returns the next state for one action. It never changes the state it was given.
const filingAgentRunReducer = (
  state: FilingAgentRunState,
  action: FilingAgentRunAction,
): FilingAgentRunState => {
  switch (action.type) {
    case "started":
      return { status: "running", steps: [], result: null, errorMessage: null };
    case "stepReceived":
      return { ...state, steps: [...state.steps, action.step] };
    case "finished":
      return { ...state, status: "finished", result: action.result };
    // The steps that arrived before Stop are kept.
    case "stopped":
      return { ...state, status: "stopped" };
    // The steps that arrived before the failure are kept.
    case "failed":
      return {
        ...state,
        status: "failed",
        errorMessage: action.errorMessage,
      };
  }
};

export default function FilingAgent() {
  const [runState, dispatch] = useReducer(
    filingAgentRunReducer,
    initialFilingAgentRunState,
  );
  const isRunning = runState.status === "running";
  const [lastRequest, setLastRequest] = useState<FilingAgentRequest>({
    question: "",
    runIdentifier: null,
  });
  // The run highlighted in the recent results.
  const [selectedRunIdentifier, setSelectedRunIdentifier] = useState<
    number | null
  >(null);
  // Increased after each answer so the recent results load again.
  const [historyVersion, setHistoryVersion] = useState(0);
  const pendingRequest = useRef<AbortController | null>(null);
  // The question box, so Stop can hand the keyboard focus back to it.
  const questionInputReference = useRef<HTMLTextAreaElement | null>(null);

  // Leaving the page cancels a request that is still waiting.
  useEffect(() => () => pendingRequest.current?.abort(), []);

  // Asks a new question, or reopens a saved run without a model call.
  const showResult = async (request: FilingAgentRequest) => {
    pendingRequest.current?.abort();
    const controller = new AbortController();
    pendingRequest.current = controller;
    dispatch({ type: "started" });
    setLastRequest(request);
    setSelectedRunIdentifier(request.runIdentifier);

    try {
      let result = null as FilingAgentRunResponse | null;
      if (request.runIdentifier === null) {
        await getStreaming(
          { question: request.question },
          (streamEvent: FilingAgentStreamEvent) => {
            // A cancelled request must not add to the run that replaced it.
            if (controller.signal.aborted) return;
            if (streamEvent.event === "step") {
              dispatch({ type: "stepReceived", step: streamEvent.data });
            } else if (streamEvent.event === "result") {
              result = streamEvent.data;
            } else if (streamEvent.event === "error") {
              throw new Error(streamEvent.data.message);
            }
          },
          controller.signal,
        );
      } else {
        const savedRun = await getSavedFilingAgentRun(
          request.runIdentifier,
          controller.signal,
        );
        if (!savedRun.result) {
          throw new Error("This saved result has no answer to show.");
        }
        result = savedRun.result;
      }
      if (controller.signal.aborted) return;
      if (result === null) {
        throw new Error("The filing agent stopped before it sent an answer.");
      }
      dispatch({ type: "finished", result });
      if (request.runIdentifier === null) {
        setSelectedRunIdentifier(result.runIdentifier);
        setHistoryVersion((version) => version + 1);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      dispatch({
        type: "failed",
        errorMessage:
          error instanceof Error
            ? error.message
            : "The question could not be answered.",
      });
    } finally {
      // A newer request may have replaced this one; only the current one clears the reference.
      if (pendingRequest.current === controller) {
        pendingRequest.current = null;
      }
    }
  };

  // Cancels the run in progress and keeps the steps received so far.
  const stopRun = () => {
    pendingRequest.current?.abort();
    dispatch({ type: "stopped" });
    // The Stop button disappears, so the focus would otherwise be lost.
    questionInputReference.current?.focus();
  };

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">Filing agent</h1>
        <p className="text-muted-foreground">
          Ask what a US-listed company reported or what one of its filings says.
        </p>
      </div>
      <div className="space-y-4">
        <FilingAgentQuestionForm
          isLoading={isRunning}
          questionInputReference={questionInputReference}
          onAsk={(question) =>
            void showResult({ question, runIdentifier: null })
          }
        />
        <FilingAgentAnswer
          question={lastRequest.question}
          runStatus={runState.status}
          runSteps={runState.steps}
          filingAgentResult={runState.result}
          filingAgentError={runState.errorMessage}
          onStop={stopRun}
          onRetry={() => void showResult(lastRequest)}
        />
        {/* Recent results come last, so the question and its answer stay at the top. */}
        <FilingAgentHistory
          selectedRunIdentifier={selectedRunIdentifier}
          refreshVersion={historyVersion}
          onSelectRun={(run) =>
            void showResult({
              question: run.question,
              runIdentifier: run.runIdentifier,
            })
          }
        />
      </div>
    </main>
  );
}
