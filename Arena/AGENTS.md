# Physlib Arena

- Start with the local commands and component contracts in the [developer guide](DEVELOPMENT.md). Follow the [design guide](DESIGN.md) for markup and UI review.
- Reuse `button` for actions, `button button--blue-dark` or `button primary` for strong actions, `filter-chip` for selectable filters, and `filter-chip status-chip` for ticket status. Use the shared theme tokens for link, selection, and focus colors. [Palette and controls](DEVELOPMENT.md#palette-and-controls)
- Preserve ticket revision and checkpoint semantics, authorization, and public API compatibility when editing a component. [Agent workflow](AGENT_WORKFLOW.md) · [API boundaries](backend/README.md#service-boundaries)
