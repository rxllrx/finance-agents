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
