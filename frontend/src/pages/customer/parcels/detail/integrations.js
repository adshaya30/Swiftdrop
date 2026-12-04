import { useEffect, useState } from 'react';
import ProofViewer from '../../../courier/components/ProofViewer';
import ReceiptButton from '../../../merchant/components/ReceiptButton';
import ParcelTimeline from '../../../public/components/ParcelTimeline';
import { getTimeline } from '../../../../api/tracking';
import {
  getPublicTracking,
  isTerminalStatus,
  publicTrackingStreamUrl,
} from '../../../../services/trackingService';

const POLL_INTERVAL_MS = 20000;

export const ownerIntegrations = {
  ProofViewer,
  getTimeline,
  ParcelTimeline,
  ReceiptButton,
};

/**
 * Live status stream for customer parcel details (Bug A).
 * Connects via same-origin SSE (/api/v1/public/tracking/{trackingNumber}/stream).
 * If the stream cannot connect or errors, falls back to polling every 20 seconds;
 * reports 'unavailable' only when both the stream and polling fail.
 */
export function useCustomerStatusStream(trackingNumber, { onStatus } = {}) {
  const [mode, setMode] = useState('live');

  useEffect(() => {
    if (!trackingNumber) {
      setMode('live');
      return undefined;
    }

    let stopped = false;
    let source = null;
    let pollTimer = null;
    let streamFailed = false;
    setMode('live');

    const stopAll = () => {
      stopped = true;
      if (source) {
        source.close();
        source = null;
      }
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const pollOnce = async () => {
      if (stopped) return;
      try {
        const view = await getPublicTracking(trackingNumber);
        if (stopped) return;
        setMode('polling');
        onStatus?.();
        if (isTerminalStatus(view?.status)) {
          stopAll();
        }
      } catch {
        if (!stopped && streamFailed) {
          setMode('unavailable');
        }
      }
    };

    const startPollingFallback = () => {
      streamFailed = true;
      if (source) {
        source.close();
        source = null;
      }
      if (stopped || pollTimer) return;
      setMode('polling');
      void pollOnce();
      pollTimer = setInterval(() => {
        void pollOnce();
      }, POLL_INTERVAL_MS);
    };

    if (typeof EventSource !== 'function') {
      startPollingFallback();
      return stopAll;
    }

    try {
      source = new EventSource(publicTrackingStreamUrl(trackingNumber));
      source.addEventListener('snapshot', (event) => {
        if (stopped) return;
        try {
          const payload = JSON.parse(event.data);
          if (isTerminalStatus(payload?.status)) {
            stopAll();
          }
        } catch {
          // Ignore malformed frame.
        }
      });
      source.addEventListener('status', (event) => {
        if (stopped) return;
        setMode('live');
        onStatus?.();
        try {
          const payload = JSON.parse(event.data);
          if (isTerminalStatus(payload?.status)) {
            stopAll();
          }
        } catch {
          // Ignore malformed frame.
        }
      });
      source.onerror = () => {
        if (!stopped) {
          startPollingFallback();
        }
      };
    } catch {
      startPollingFallback();
    }

    return stopAll;
  }, [trackingNumber, onStatus]);

  return mode;
}

export const hasCustomerStatusStream = true;
