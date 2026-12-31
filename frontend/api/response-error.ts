// The conversation asked for does not exist, as opposed to a failed request.
export class ConversationNotFoundError extends Error {}

const readResponseErrorMessage = async (
  response: Response,
  fallbackMessage: string,
): Promise<string> => {
  let responseBody: unknown;
  try {
    responseBody = await response.json();
  } catch {
    return fallbackMessage;
  }

  if (
    typeof responseBody === "object" &&
    responseBody !== null &&
    "detail" in responseBody &&
    typeof responseBody.detail === "string" &&
    responseBody.detail.trim() !== ""
  ) {
    return responseBody.detail;
  }

  return fallbackMessage;
};

export { readResponseErrorMessage };
