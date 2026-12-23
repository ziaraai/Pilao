import { Conversation } from "@elevenlabs/client";

import type { Line, LiveTicket, Told } from "@/lib/live";

/**
 * The only file that knows the library of ElevenLabs (ADR-073). It is heavy: imported when the
 * window of the assistant opens, never with the page.
 */
export async function connect(ticket: LiveTicket, told: Told): Promise<Line> {
  const talk = await Conversation.startSession({
    ...(ticket.transport === "webrtc"
      ? { conversationToken: ticket.ticket }
      : { signedUrl: ticket.ticket }),
    // the library waits 3 seconds on Android, for a first sentence that Pilao does not say
    connectionDelay: { default: 0, android: 0, ios: 0 },
    onMessage: ({ role, message }) => {
      if (role === "user") told.heard(message);
    },
    onModeChange: ({ mode }) => told.speaks(mode === "speaking"),
    onVadScore: ({ vadScore }) => told.voice(vadScore > 0.5),
    onDisconnect: (end) =>
      told.over(
        end.reason === "error",
        end.reason === "error"
          ? end.message
          : end.reason === "agent"
            ? end.closeReason
            : undefined,
      ),
  });
  return {
    level: () => talk.getInputVolume(),
    volume(level) {
      talk.setVolume({ volume: level });
      // an iPhone ignores the volume of a page's player: only « muted » works there
      for (const player of document.querySelectorAll<HTMLAudioElement>(
        "body > audio",
      ))
        player.muted = level === 0;
    },
    end: () => void talk.endSession().catch(() => undefined),
  };
}
