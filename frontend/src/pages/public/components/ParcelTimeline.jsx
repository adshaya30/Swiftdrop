import React from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import TrackingEventCard from '../../../components/TrackingEventCard';
import { tokens } from '../../../theme/theme';

/**
 * Shared parcel timeline list used by customer, merchant, and admin parcel detail views.
 * Accepts either TimelineResponse (`timeline.history`), `{ events }`, or an array directly.
 */
export function ParcelTimeline({ timeline, events }) {
  const items = Array.isArray(events)
    ? events
    : Array.isArray(timeline?.history)
      ? timeline.history
      : Array.isArray(timeline?.events)
        ? timeline.events
        : Array.isArray(timeline)
          ? timeline
          : [];

  if (items.length === 0) {
    return (
      <Typography variant="body2" sx={{ color: tokens.palette.mutedText }}>
        No timeline events recorded yet.
      </Typography>
    );
  }

  return (
    <Box component="ol" sx={{ m: 0, p: 0 }} aria-label="Parcel status history">
      {items.map((entry, index) => {
        const status = entry?.toStatus || entry?.status || 'CREATED';
        return (
          <React.Fragment key={`${entry?.sequence ?? index}-${status}-${entry?.at ?? ''}`}>
            <TrackingEventCard
              status={status}
              at={entry?.at}
              failureReasonLabel={entry?.failureReasonLabel || entry?.failureReasonCode}
            />
            {(entry?.actorRole || entry?.note) && (
              <Box sx={{ pl: 0.5, pb: 1, color: tokens.palette.mutedText }}>
                <Typography variant="caption" sx={{ display: 'block', overflowWrap: 'anywhere' }}>
                  {[entry.actorRole ? `Actor: ${entry.actorRole}` : null, entry.note].filter(Boolean).join(' · ')}
                </Typography>
              </Box>
            )}
          </React.Fragment>
        );
      })}
    </Box>
  );
}

export default ParcelTimeline;
