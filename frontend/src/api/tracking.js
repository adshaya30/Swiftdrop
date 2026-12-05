import { apiRequest } from './http';

/**
 * FR-TRK-004: Authenticated timeline view for parcel owner (customer/merchant),
 * assigned courier, or admin.
 */
export function getTimeline(parcelId) {
  return apiRequest('GET', `/api/v1/tracking/parcels/${encodeURIComponent(parcelId)}/timeline`);
}

export default { getTimeline };
