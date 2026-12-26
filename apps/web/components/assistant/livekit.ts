import {
  ConnectionQuality,
  ConnectionState,
  createAudioAnalyser,
  DisconnectReason,
  Room,
  RoomEvent,
  Track,
  type LocalAudioTrack,
  type Participant,
} from "livekit-client";

import type { Line, LiveTicket, Told } from "@/lib/live";

const STATE = "lk.agent.state";
const FINAL = "lk.transcription_final";
const ALONE = 1200; // ms: Pilao leaves just before the room is closed, when all is well
const RECONNECTING = 8000; // ms: then ElevenLabs is quicker

/**
 * The only file that knows LiveKit's library (ADR-094): a room where Pilao's own voice service
 * waits. Resolved once it listens; the page tells the rest apart as with ElevenLabs.
 */
export async function connect(ticket: LiveTicket, told: Told): Promise<Line> {
  const room = new Room({ adaptiveStream: false, dynacast: false });
  const players: HTMLMediaElement[] = [];
  const timers: ReturnType<typeof setTimeout>[] = [];
  let level: () => number = () => 0;
  let quiet = () => undefined as void;
  let volume = 1;
  let ended = false;
  let ready: () => void = () => undefined;
  let failed: (why: Error) => void = () => undefined;
  const listening = new Promise<void>((done, no) => {
    ready = done;
    failed = no;
  });
  listening.catch(() => undefined); // it may be over before anyone waits for it

  function over(lost: boolean, why?: string) {
    if (ended) return;
    end();
    failed(new Error(why ?? "la salle est fermée"));
    told.over(lost, why);
  }
  function end() {
    ended = true;
    timers.forEach(clearTimeout);
    quiet();
    for (const player of players) player.remove();
    void room.disconnect().catch(() => undefined);
  }

  function look(who: Participant) {
    const state = who.attributes[STATE];
    if (who.isLocal || !state) return;
    if (state === "listening") ready();
    told.speaks(state === "speaking");
  }

  room.registerTextStreamHandler("lk.transcription", async (reader, who) => {
    const mine = who.identity === room.localParticipant.identity;
    if (!mine || reader.info.attributes?.[FINAL] !== "true") return;
    const text = await reader.readAll().catch(() => "");
    if (!ended && text) told.heard(text);
  });
  room
    .on(RoomEvent.ParticipantAttributesChanged, (_, who) => look(who))
    .on(RoomEvent.ParticipantConnected, look)
    .on(RoomEvent.ActiveSpeakersChanged, (speakers) =>
      told.voice(speakers.some((who) => who.isLocal)),
    )
    .on(RoomEvent.TrackSubscribed, (track) => {
      if (track.kind !== Track.Kind.Audio) return;
      const player = track.attach();
      players.push(player);
      document.body.append(player);
      loud();
    })
    .on(RoomEvent.ParticipantDisconnected, () => {
      timers.push(
        setTimeout(() => over(true, "Pilao a quitté la salle"), ALONE),
      );
    })
    .on(RoomEvent.ConnectionQualityChanged, (quality, who) => {
      // its voice stops in the middle of a word: LiveKit says that it left twenty seconds later
      const speaking = who.attributes[STATE] === "speaking";
      if (!who.isLocal && speaking && quality === ConnectionQuality.Lost)
        over(true, "la voix s'est arrêtée");
    })
    .on(RoomEvent.SignalReconnecting, waitForIt)
    .on(RoomEvent.Reconnecting, waitForIt)
    .on(RoomEvent.Disconnected, (reason) =>
      over(
        reason !== DisconnectReason.ROOM_DELETED,
        `fermée (${DisconnectReason[reason ?? 0]})`,
      ),
    );

  function waitForIt() {
    timers.push(
      setTimeout(() => {
        if (room.state !== ConnectionState.Connected)
          over(true, "réseau coupé");
      }, RECONNECTING),
    );
  }

  function loud() {
    for (const player of players) {
      player.volume = volume;
      player.muted = volume === 0; // an iPhone knows only this
    }
  }

  try {
    await room.connect(ticket.address, ticket.ticket);
    const { track } =
      (await room.localParticipant.setMicrophoneEnabled(true)) ?? {};
    if (track) {
      const heard = createAudioAnalyser(track as LocalAudioTrack);
      level = heard.calculateVolume;
      quiet = () => void heard.cleanup();
    }
    room.remoteParticipants.forEach(look);
    await listening;
  } catch (err) {
    end();
    throw err;
  }
  told.voice(false); // it does tell: a silence that lasts closes the microphone
  return {
    level: () => level(),
    volume(next) {
      volume = next;
      loud();
    },
    end,
  };
}
