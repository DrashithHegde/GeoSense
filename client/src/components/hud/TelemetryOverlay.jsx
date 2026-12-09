// ─────────────────────────────────────────────────────────────────────────────
// TelemetryOverlay
// Bottom-right technical telemetry & geospatial specs overlay
// ─────────────────────────────────────────────────────────────────────────────

export default function TelemetryOverlay({ surface }) {
    const timestamp = surface?.source_period?.end || surface?.source_timestamp;
    const date = timestamp?.replace(/^(\d{4})(\d{2})(\d{2})T/, "$1-$2-$3T").slice(0, 10);
    const coverage = surface?.coverage?.supported_percent;
    const label = surface?.status === "expired" ? "Expired" :
        surface?.available === false || !surface ? "Unavailable" :
        Number.isFinite(coverage) ? `Station coverage ${coverage}%` : "Available";
    return (
        <div
            style={{
                position: "fixed",
                bottom: 30,
                right: 12,
                zIndex: 40,
                fontFamily: "'DM Mono', monospace",
                fontSize: "0.62rem",
                letterSpacing: "0.12em",
                color: "#d97f2a",
                textShadow: "0 0 8px rgba(217, 127, 42, 0.5)",
                pointerEvents: "none",
                lineHeight: 1.8,
                textAlign: "right",
            }}
        >
            <div
                style={{
                    fontSize: "0.55rem",
                }}
            >
                {date ? `Source ${date}` : "Source date unavailable"}
            </div>
            <div
                style={{
                    fontSize: "0.55rem",
                }}
            >
                {label}
            </div>
        </div>
    );
}
