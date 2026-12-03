"""Save a ticket's first draft the way an agent does: invite, claim, submit."""

INVITE_PATH = "/api/goals/draft-invite"
AGENT_PATH = "/api/goals/draft-agent"
FOLDER = "QuantumMechanics"
DESCRIPTION = ("Derive the classical limit of the result and check it against the known expression. "
               "State the regime in which the two agree.")
CRITERIA = "Show that the limit agrees with the known expression."
ROADMAP = ("# Approach\nTake the limit directly.\n\n"
           "# Steps\n1. Derive the limit\nTake the limit and compare it with the known expression.\n\n"
           "# Acceptance criteria\n" + CRITERIA)


def submission(description=DESCRIPTION, roadmap=ROADMAP, folder=FOLDER):
    return {"action": "submit", "description": description, "roadmap": roadmap, "folder": folder}


def claim_draft(request, goal_id, revision, **signed_in):
    """Invite an agent as the signed-in user and claim the ticket.

    Returns the claimed pairing code and None, or None and the refusing (status, body).
    """
    status, invite = request(INVITE_PATH, {"id": goal_id, "revision": revision}, **signed_in)
    if status != 201:
        return None, (status, invite)
    status, claim = request(AGENT_PATH, {"action": "claim"}, token=invite["pairing_code"])
    if status != 200:
        return None, (status, claim)
    return invite["pairing_code"], None


def agent_draft(request, goal_id, revision, *, description=DESCRIPTION, roadmap=ROADMAP, folder=FOLDER, **signed_in):
    """Draft a proposal through the agent path and return the (status, body) of the step that ended it.

    `request` is a test client that takes `token=` for the pairing code; `signed_in` is how that client
    names the user who asks for the handoff, for example `cookie=session`.
    """
    token, refusal = claim_draft(request, goal_id, revision, **signed_in)
    if refusal:
        return refusal
    return request(AGENT_PATH, submission(description, roadmap, folder), token=token)
