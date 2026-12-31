import { apiPaths } from "@/constants/api";
import type {
  FilingAgentQuestionRequest,
  FilingAgentRunResponse,
  FilingAgentStreamEvent,
  SavedFilingAgentConversation,
  SavedFilingAgentConversationSummary,
  SavedFilingAgentRun,
  SavedFilingAgentRunSummary,
} from "@/types/filingAgent";

import {
  ConversationNotFoundError,
  readResponseErrorMessage,
} from "@/api/response-error";

const readFilingAgentResponse = async <ResponseBody>(
  response: Response,
  fallbackMessage: string,
): Promise<ResponseBody> => {
  if (!response.ok) {
    throw new Error(await readResponseErrorMessage(response, fallbackMessage));
  }
  return response.json();
};

const getStreaming = async (
  filingAgentRequest: FilingAgentQuestionRequest,
  onEvent: (streamEvent: FilingAgentStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> => {
  let response: Response;
  try {
    response = await fetch(apiPaths.filingAgentQuestionsStream, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(filingAgentRequest),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    // No response at all: the network is down or the frontend server is not running.
    throw new Error(
      "The question could not be sent. Check your network or try again later.",
    );
  }

  if (!response.ok) {
    throw new Error(
      await readResponseErrorMessage(
        response,
        "The filing agent could not answer. Please try again later.",
      ),
    );
  }

  if (response.body === null) {
    throw new Error("No response body");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try {
      chunk = await reader.read();
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        throw error;
      }
      // The connection dropped after the stream had started.
      throw new Error(
        "The connection was lost before the answer arrived. Please try again.",
      );
    }
    const { done, value } = chunk;
    if (done) {
      break;
    }
    // stream: true keeps a character that is split across two chunks intact.
    buffer += decoder.decode(value, { stream: true });

    // A blank line ends one message; an unfinished message stays in the buffer.
    let separatorIndex = buffer.indexOf("\n\n");
    while (separatorIndex !== -1) {
      const message = buffer.slice(0, separatorIndex);
      buffer = buffer.slice(separatorIndex + 2);

      let eventName = "";
      let dataText = "";
      for (const line of message.split("\n")) {
        if (line.startsWith("event: ")) {
          eventName = line.slice("event: ".length);
        } else if (line.startsWith("data: ")) {
          dataText = line.slice("data: ".length);
        }
      }
      onEvent({
        event: eventName,
        data: JSON.parse(dataText),
      } as FilingAgentStreamEvent);

      separatorIndex = buffer.indexOf("\n\n");
    }
  }
};

const askFilingAgent = async (
  filingAgentRequest: FilingAgentQuestionRequest,
  signal?: AbortSignal,
): Promise<FilingAgentRunResponse> => {
  let response: Response;
  try {
    response = await fetch(apiPaths.filingAgentQuestions, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(filingAgentRequest),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    // No response at all: the network is down or the frontend server is not running.
    throw new Error(
      "The question could not be sent. Check your network or try again later.",
    );
  }

  return readFilingAgentResponse(
    response,
    "The filing agent could not answer. Please try again later.",
  );
};

const listRecentFilingAgentRuns = async (
  signal?: AbortSignal,
): Promise<SavedFilingAgentRunSummary[]> => {
  const response = await fetch(apiPaths.filingAgentRuns, {
    cache: "no-store",
    signal,
  });
  return readFilingAgentResponse(
    response,
    "Recent results could not be loaded.",
  );
};

const listRecentFilingAgentConversations = async (
  signal?: AbortSignal,
): Promise<SavedFilingAgentConversationSummary[]> => {
  const response = await fetch(apiPaths.filingAgentConversations, {
    cache: "no-store",
    signal,
  });
  return readFilingAgentResponse(
    response,
    "Conversations could not be loaded.",
  );
};

const getSavedFilingAgentRun = async (
  runIdentifier: number,
  signal?: AbortSignal,
): Promise<SavedFilingAgentRun> => {
  const response = await fetch(apiPaths.filingAgentRun(runIdentifier), {
    cache: "no-store",
    signal,
  });
  return readFilingAgentResponse(
    response,
    "The saved result could not be loaded.",
  );
};

const getSavedFilingAgentConversation = async (
  threadIdentifier: string,
  signal?: AbortSignal,
): Promise<SavedFilingAgentConversation> => {
  const response = await fetch(
    apiPaths.filingAgentConversation(threadIdentifier),
    { cache: "no-store", signal },
  );
  // Told apart from other failures so the page can show its "not found" line.
  if (response.status === 404) {
    throw new ConversationNotFoundError("That conversation was not found.");
  }
  return readFilingAgentResponse(
    response,
    "The conversation could not be loaded.",
  );
};

export {
  askFilingAgent,
  getSavedFilingAgentConversation,
  getSavedFilingAgentRun,
  listRecentFilingAgentConversations,
  listRecentFilingAgentRuns,
  getStreaming,
};
