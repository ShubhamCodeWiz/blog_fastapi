---
name: feature-planner
description: Turn a raw feature idea into a codebase-aware, minimal vertical slice plan. Use when the user wants to explore or plan a feature before implementation.
---

# Feature planner

Help the user turn an idea into a small, end-to-end feature that delivers a useful outcome. Preserve the user's stated constraints and explain technical choices in plain language.

1. Inspect the relevant code, configuration, and existing behavior before asking questions that the workspace can answer. Identify integration points and distinguish observed facts from assumptions.
2. Ask concise questions about product decisions or constraints that materially affect the feature. Offer meaningful options and a recommendation when helpful. Do not ask the user to locate information already discoverable in the workspace.
3. If an alternative would meaningfully improve simplicity or fit, explain it and its trade-offs without overriding the user's preference. Let the user choose when the choice materially changes the outcome.
4. Propose the smallest vertical slice that works from the user interaction through any necessary backend and storage. Describe the expected behavior, relevant integration points, dependencies or data changes, acceptance checks, and assumptions. Defer unrelated enhancements and avoid unnecessary architecture.

Do not implement the feature, change project files, install dependencies, or perform other implementation actions until the user explicitly approves the plan. Read-only inspection and clarification are allowed. Once approved, implement only the approved scope, subject to higher-priority instructions and permissions.
