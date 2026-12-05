package com.swiftdrop.parcel.messaging;

import com.swiftdrop.common.events.EventEnvelope;
import com.swiftdrop.common.events.EventTypes;
import com.swiftdrop.common.events.ProcessedEvents;
import com.swiftdrop.common.events.RetryableEventException;
import com.swiftdrop.common.events.data.DeliveryAssignedData;
import com.swiftdrop.common.events.data.DeliveryUnassignedData;
import com.swiftdrop.parcel.domain.Parcel;
import com.swiftdrop.parcel.domain.ParcelRepository;
import java.util.Objects;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Bug B (SRS 3.5): Keeps parcels.courier_first_name synchronized with delivery.assigned / delivery.unassigned
 * so customer/merchant parcel detail responses return the assigned courier's first name only.
 */
@Service
public class ParcelEventHandler {

    private final ProcessedEvents processedEvents;
    private final ParcelRepository parcels;

    public ParcelEventHandler(ProcessedEvents processedEvents, ParcelRepository parcels) {
        this.processedEvents = Objects.requireNonNull(processedEvents, "processedEvents");
        this.parcels = Objects.requireNonNull(parcels, "parcels");
    }

    @Transactional
    public void handle(EventEnvelope<?> event) {
        if (!processedEvents.firstTime(event.eventId())) {
            return;
        }
        if (EventTypes.DELIVERY_ASSIGNED.equals(event.eventType())
                && event.data() instanceof DeliveryAssignedData data) {
            Parcel parcel = parcels.findById(data.parcelId())
                    .orElseThrow(() -> new RetryableEventException("Parcel not found yet for delivery.assigned"));
            parcel.setCourierFirstName(data.courierFirstName());
            parcels.save(parcel);
        } else if (EventTypes.DELIVERY_UNASSIGNED.equals(event.eventType())
                && event.data() instanceof DeliveryUnassignedData data) {
            Parcel parcel = parcels.findById(data.parcelId())
                    .orElseThrow(() -> new RetryableEventException("Parcel not found yet for delivery.unassigned"));
            parcel.setCourierFirstName(null);
            parcels.save(parcel);
        } else {
            throw new IllegalArgumentException("Unsupported event payload for parcel.events");
        }
    }
}
