/** DOM events shared between independent parts of the frontend. */
export const APP_EVENTS = {
  clearMessages: "vectora:clear-messages",
  branchSelected: "vectora:branch-selected",
  threadRewound: "vectora:thread-rewound",
  registeredModelsUpdated: "vectora:registered-models-updated",
} as const;
