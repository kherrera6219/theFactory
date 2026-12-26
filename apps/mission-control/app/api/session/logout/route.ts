import { NextResponse } from "next/server";

import {
  clearOperatorSessionCookie,
  getOperatorSessionFromRequest,
  revokeOperatorSessionSid,
} from "../../../lib/server/operator-session";

export const runtime = "nodejs";

export async function POST(request: Request) {
  const session = getOperatorSessionFromRequest(request);
  if (session) {
    revokeOperatorSessionSid(session.sid, session.exp);
  }
  const response = NextResponse.json({ logged_out: true });
  clearOperatorSessionCookie(response);
  return response;
}
