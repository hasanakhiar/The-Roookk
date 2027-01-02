"use client";

import { useState, useSyncExternalStore } from "react";

import LiveClock from "@/components/clock/LiveClock";
import LocalClock from "@/components/clock/LocalClock";
import PairingScreen from "@/components/clock/PairingScreen";

const noopSubscribe = () => () => {};

/** /clock/demo is a standalone clock; any other id is a match to pair with. */
export default function ClockScreen({ id }: { id: string }) {
  const storageKey = `roook_clock_pin:${id}`;
  // undefined = not touched on this page load, so fall back to the stored PIN.
  const [chosenPin, setChosenPin] = useState<string | null | undefined>(undefined);
  const [standalone, setStandalone] = useState(id === "demo");

  // sessionStorage keeps the phone paired across a refresh, but not for the
  // next person who borrows it.
  const storedPin = useSyncExternalStore(
    noopSubscribe,
    () => sessionStorage.getItem(storageKey),
    () => null
  );
  const pin = chosenPin === undefined ? storedPin : chosenPin;

  if (standalone) return <LocalClock />;

  if (!pin) {
    return (
      <PairingScreen
        onPair={(next) => {
          sessionStorage.setItem(storageKey, next);
          setChosenPin(next);
        }}
        onSkip={() => setStandalone(true)}
      />
    );
  }

  return (
    <LiveClock
      matchId={id}
      // TODO(auth): send the BoardDeviceToken once the API can exchange a PIN for one.
      token={pin}
      onUnpair={() => {
        sessionStorage.removeItem(storageKey);
        setChosenPin(null);
      }}
    />
  );
}
