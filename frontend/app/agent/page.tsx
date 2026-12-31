"use client";

import { Suspense, useEffect, useRef, useReducer, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import {
  getSavedFilingAgentConversation,
  getSavedFilingAgentRun,
  getStreaming,
} from "@/api/filingAgent";
import { ConversationNotFoundError } from "@/api/response-error";
import FilingAgentAnswer from "@/components/filing-agent/FilingAgentAnswer";
import FilingAgentEarlierTurns from "@/components/filing-agent/FilingAgentEarlierTurns";
import FilingAgentHistory from "@/components/filing-agent/FilingAgentHistory";
import FilingAgentQuestionForm from "@/components/filing-agent/FilingAgentQuestionForm";
import type {
  FilingAgentConversationTurn,
  FilingAgentRunResponse,
  FilingAgentRunStatus,
  FilingAgentRunStep,
  FilingAgentStreamEvent,
} from "@/types/filingAgent";

// What the answer card was last asked to show: a new question (runIdentifier is null),
// a saved run, or a saved conversation. Kept so Retry can repeat the same request.
type FilingAgentRequest = {
  question: string;
  runIdentifier: number | null;
  // The saved conversation to open with all its turns; null for a new question
  // and for a run saved without a thread.
  savedThreadIdentifier: string | null;
};

// What the answer card is showing, and the conversation it belongs to.
// The steps fill in one by one while a question runs.
type FilingAgentRunState = {
  status: FilingAgentRunStatus;
  // The question of the run in the answer card.
  question: string;
  steps: FilingAgentRunStep[];
  result: FilingAgentRunResponse | null;
  errorMessage: string | null;
  // The conversation the next question continues; null when it starts a new one.
  threadIdentifier: string | null;
  // The finished turns of the conversation before the run in the answer card.
  earlierTurns: FilingAgentConversationTurn[];
  // A saved conversation that cannot be continued is on the page.
  isReadOnlyConversation: boolean;
};

const initialFilingAgentRunState: FilingAgentRunState = {
  status: "idle",
  question: "",
  steps: [],
  result: null,
  errorMessage: null,
  threadIdentifier: null,
  earlierTurns: [],
  isReadOnlyConversation: false,
};

// What can happen to a run. The type field tells the shapes apart.
type FilingAgentRunAction =
  // continuesConversation is true for a follow-up in an open conversation.
  | { type: "started"; question: string; continuesConversation: boolean }
  | { type: "stepReceived"; step: FilingAgentRunStep }
  // continuesConversation is false for a saved result, which shows one run only.
  // question is the question the result answers.
  | {
      type: "finished";
      question: string;
      result: FilingAgentRunResponse;
      continuesConversation: boolean;
    }
  // A saved conversation was loaded; turns is never empty.
  | {
      type: "conversationOpened";
      turns: FilingAgentConversationTurn[];
      threadIdentifier: string;
      canContinue: boolean;
    }
  | { type: "stopped" }
  | { type: "failed"; errorMessage: string }
  | { type: "conversationCleared" };

// Returns the next state for one action. It never changes the state it was given.
const filingAgentRunReducer = (
  state: FilingAgentRunState,
  action: FilingAgentRunAction,
): FilingAgentRunState => {
  switch (action.type) {
    case "started": {
      // In an open conversation the answer on the card joins the earlier turns.
      // Otherwise the question starts a new conversation and the earlier turns go.
      return {
        status: "running",
        question: action.question,
        steps: [],
        result: null,
        errorMessage: null,
        threadIdentifier: action.continuesConversation
          ? state.threadIdentifier
          : null,
        earlierTurns:
          action.continuesConversation && state.result !== null
            ? [
                ...state.earlierTurns,
                { question: state.question, result: state.result },
              ]
            : [],
        isReadOnlyConversation: false,
      };
    }
    case "stepReceived":
      return { ...state, steps: [...state.steps, action.step] };
    case "finished":
      return {
        ...state,
        status: "finished",
        question: action.question,
        result: action.result,
        threadIdentifier: action.continuesConversation
          ? action.result.threadIdentifier
          : null,
      };
    // The latest turn goes on the answer card and the others above it. A
    // conversation that cannot be continued is only shown: the next question
    // starts a new one.
    case "conversationOpened": {
      const latestTurn = action.turns[action.turns.length - 1];
      return {
        ...state,
        status: "finished",
        question: latestTurn.question,
        result: latestTurn.result,
        threadIdentifier: action.canContinue ? action.threadIdentifier : null,
        earlierTurns: action.turns.slice(0, -1),
        isReadOnlyConversation: !action.canContinue,
      };
    }
    // The steps that arrived before Stop are kept. The backend may have saved part
    // of the stopped turn in the thread, so the conversation is not continued.
    case "stopped":
      return { ...state, status: "stopped", threadIdentifier: null };
    // The steps that arrived before the failure are kept; the conversation ends
    // for the same reason as after Stop.
    case "failed":
      return {
        ...state,
        status: "failed",
        errorMessage: action.errorMessage,
        threadIdentifier: null,
      };
    case "conversationCleared":
      return initialFilingAgentRunState;
  }
};

function FilingAgentConversationPage() {
  const [runState, dispatch] = useReducer(
    filingAgentRunReducer,
    initialFilingAgentRunState,
  );
  const router = useRouter();
  const searchParameters = useSearchParams();
  const conversationInAddress = searchParameters.get("conversation");
  const isRunning = runState.status === "running";
  const isConversationOpen = !isRunning && runState.threadIdentifier !== null;
  // Something is on the page, but the next question will not continue it.
  const isConversationEnded =
    !isRunning &&
    runState.status !== "idle" &&
    runState.threadIdentifier === null;
  const [lastRequest, setLastRequest] = useState<FilingAgentRequest>({
    question: "",
    runIdentifier: null,
    savedThreadIdentifier: null,
  });
  // The run highlighted in the recent results.
  const [selectedRunIdentifier, setSelectedRunIdentifier] = useState<
    number | null
  >(null);
  // Increased after each answer so the recent results load again.
  const [historyVersion, setHistoryVersion] = useState(0);
  // The conversation named in the address does not exist; shown until the next request.
  const [isConversationNotFound, setIsConversationNotFound] = useState(false);
  const pendingRequest = useRef<AbortController | null>(null);
  // The question box, so Stop can hand the keyboard focus back to it.
  const questionInputReference = useRef<HTMLTextAreaElement | null>(null);

  const urlChange = (url: string | null) => {
    if (url === null) {
      router.replace("/agent", { scroll: false });
      return;
    }

    router.replace(`/agent?conversation=${url}`, { scroll: false });
  };

  // Leaving the page cancels a request that is still waiting.
  useEffect(() => () => pendingRequest.current?.abort(), []);

  // Asks a new question, or reopens a saved run or conversation without a model call.
  const showResult = async (request: FilingAgentRequest) => {
    pendingRequest.current?.abort();
    const controller = new AbortController();
    pendingRequest.current = controller;
    // A saved result is not part of the conversation on the page.
    const threadIdentifier =
      request.runIdentifier === null ? runState.threadIdentifier : null;
    dispatch({
      type: "started",
      question: request.question,
      continuesConversation: threadIdentifier !== null,
    });
    setLastRequest(request);
    setSelectedRunIdentifier(request.runIdentifier);
    setIsConversationNotFound(false);

    try {
      if (request.savedThreadIdentifier !== null) {
        const savedConversation = await getSavedFilingAgentConversation(
          request.savedThreadIdentifier,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        dispatch({
          type: "conversationOpened",
          turns: savedConversation.turns,
          threadIdentifier: savedConversation.threadIdentifier,
          canContinue: savedConversation.canContinue,
        });
        urlChange(request.savedThreadIdentifier);
        return;
      }
      let result = null as FilingAgentRunResponse | null;
      let question = request.question;
      if (request.runIdentifier === null) {
        await getStreaming(
          // The first question of a conversation is sent without a thread
          // identifier, so the backend creates one.
          threadIdentifier === null
            ? { question: request.question }
            : { question: request.question, threadIdentifier },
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
        // A conversation in the list is named by its first question, while the
        // run opened from it is its latest one.
        question = savedRun.question;
      }
      if (controller.signal.aborted) return;
      if (result === null) {
        throw new Error("The filing agent stopped before it sent an answer.");
      }
      dispatch({
        type: "finished",
        question,
        result,
        continuesConversation: request.runIdentifier === null,
      });
      if (request.runIdentifier === null) {
        setSelectedRunIdentifier(result.runIdentifier);
        setHistoryVersion((version) => version + 1);
        urlChange(result.threadIdentifier);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      // The page goes back to its first-visit state, with one line saying why.
      if (error instanceof ConversationNotFoundError) {
        dispatch({ type: "conversationCleared" });
        setSelectedRunIdentifier(null);
        setIsConversationNotFound(true);
        urlChange(null);
        return;
      }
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

  useEffect(() => {
    if (conversationInAddress === null || conversationInAddress === "") return;
    // Loading the conversation named in the address is the purpose of this effect.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void showResult({
      question: "",
      runIdentifier: null,
      savedThreadIdentifier: conversationInAddress,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Cancels the run in progress and keeps the steps received so far.
  const stopRun = () => {
    pendingRequest.current?.abort();
    dispatch({ type: "stopped" });
    // The Stop button disappears, so the focus would otherwise be lost.
    questionInputReference.current?.focus();
  };

  // Leaves the conversation: the next question is the first turn of a new one.
  const startNewConversation = () => {
    dispatch({ type: "conversationCleared" });
    urlChange(null);
    setSelectedRunIdentifier(null);
    // The button disappears, so the focus would otherwise be lost.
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
        {/* The live region stays mounted so the line is announced when it appears. */}
        <p role="status" className="text-sm text-muted-foreground empty:hidden">
          {isConversationNotFound && "That conversation was not found."}
        </p>
        <FilingAgentQuestionForm
          isLoading={isRunning}
          questionInputReference={questionInputReference}
          conversationTurnCount={
            isConversationOpen ? runState.earlierTurns.length + 1 : 0
          }
          isConversationEnded={isConversationEnded}
          isReadOnlyConversation={runState.isReadOnlyConversation}
          onNewConversation={startNewConversation}
          onAsk={(question) =>
            void showResult({
              question,
              runIdentifier: null,
              savedThreadIdentifier: null,
            })
          }
        />
        <FilingAgentEarlierTurns turns={runState.earlierTurns} />
        <FilingAgentAnswer
          question={runState.question}
          runStatus={runState.status}
          runSteps={runState.steps}
          filingAgentResult={runState.result}
          filingAgentError={runState.errorMessage}
          onStop={stopRun}
          onRetry={() => void showResult(lastRequest)}
        />
        {/* The conversations come last, so the question and its answer stay at the top. */}
        <FilingAgentHistory
          selectedRunIdentifier={selectedRunIdentifier}
          refreshVersion={historyVersion}
          onSelectConversation={(conversation) =>
            void showResult({
              question: conversation.firstQuestion,
              runIdentifier: conversation.latestRunIdentifier,
              savedThreadIdentifier: conversation.threadIdentifier,
            })
          }
        />
      </div>
    </main>
  );
}

// The page reads the conversation from the address, and Next.js requires a
// Suspense boundary around a component that does so in a prerendered page.
export default function FilingAgent() {
  return (
    <Suspense fallback={null}>
      <FilingAgentConversationPage />
    </Suspense>
  );
}
