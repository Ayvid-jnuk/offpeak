export function SimulationBanner() {
  return (
    <div
      role="status"
      className="w-full bg-ink text-paper border-b border-saffron/60 px-4 py-2 text-center text-xs sm:text-sm"
    >
      <span className="font-semibold text-saffron">STAGING SIMULATION</span>{" "}
      <span className="text-paper/80">
        All payments, settlements, refunds and rewards are simulated — no real money moves.
        Phase 0 (A01–A04) remains BLOCKED.
      </span>
    </div>
  );
}
