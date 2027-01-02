import { Suspense } from "react";

import LiveMatchBoard from "@/components/LiveMatchBoard";

async function MatchContent({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <LiveMatchBoard matchId={id} />;
}

export default function MatchPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <Suspense
      fallback={
        <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-6 py-12">
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Loading match...
          </p>
        </main>
      }
    >
      <MatchContent params={params} />
    </Suspense>
  );
}
