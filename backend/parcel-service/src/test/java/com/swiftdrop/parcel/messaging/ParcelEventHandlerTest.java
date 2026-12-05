package com.swiftdrop.parcel.messaging;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import com.swiftdrop.common.events.EventEnvelope;
import com.swiftdrop.common.events.EventTypes;
import com.swiftdrop.common.events.ProcessedEvents;
import com.swiftdrop.common.events.RetryableEventException;
import com.swiftdrop.common.events.data.DeliveryAssignedData;
import com.swiftdrop.common.events.data.DeliveryUnassignedData;
import com.swiftdrop.parcel.domain.Parcel;
import com.swiftdrop.parcel.domain.ParcelRepository;
import com.swiftdrop.parcel.support.ParcelFixtures;
import java.time.Instant;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class ParcelEventHandlerTest {

    private final ProcessedEvents processedEvents = mock(ProcessedEvents.class);
    private final ParcelRepository parcels = mock(ParcelRepository.class);
    private final ParcelEventHandler handler = new ParcelEventHandler(processedEvents, parcels);

    @Test
    @DisplayName("Bug B: delivery.assigned sets courierFirstName, reassignment updates it, and delivery.unassigned clears it")
    void setsUpdatesAndClearsCourierFirstName() {
        UUID parcelId = UUID.randomUUID();
        Parcel parcel = ParcelFixtures.parcel("SD-1234567890", UUID.randomUUID(), null, null);
        when(parcels.findById(parcelId)).thenReturn(Optional.of(parcel));

        UUID event1 = UUID.randomUUID();
        when(processedEvents.firstTime(event1)).thenReturn(true);
        handler.handle(new EventEnvelope<>(event1, EventTypes.DELIVERY_ASSIGNED, 1,
                Instant.now(), UUID.randomUUID(),
                new DeliveryAssignedData(parcelId, UUID.randomUUID(), "Kamal", Instant.now())));
        assertThat(parcel.getCourierFirstName()).isEqualTo("Kamal");

        UUID event2 = UUID.randomUUID();
        when(processedEvents.firstTime(event2)).thenReturn(true);
        handler.handle(new EventEnvelope<>(event2, EventTypes.DELIVERY_ASSIGNED, 1,
                Instant.now(), UUID.randomUUID(),
                new DeliveryAssignedData(parcelId, UUID.randomUUID(), "Sunil", Instant.now())));
        assertThat(parcel.getCourierFirstName()).isEqualTo("Sunil");

        UUID event3 = UUID.randomUUID();
        when(processedEvents.firstTime(event3)).thenReturn(true);
        handler.handle(new EventEnvelope<>(event3, EventTypes.DELIVERY_UNASSIGNED, 1,
                Instant.now(), UUID.randomUUID(),
                new DeliveryUnassignedData(parcelId, Instant.now(), DeliveryUnassignedData.REASON_COURIER_DEACTIVATED)));
        assertThat(parcel.getCourierFirstName()).isNull();
    }

    @Test
    @DisplayName("Duplicate delivery.assigned eventId is ignored idempotently")
    void ignoresDuplicateEvent() {
        UUID eventId = UUID.randomUUID();
        when(processedEvents.firstTime(eventId)).thenReturn(false);

        handler.handle(new EventEnvelope<>(eventId, EventTypes.DELIVERY_ASSIGNED, 1,
                Instant.now(), UUID.randomUUID(),
                new DeliveryAssignedData(UUID.randomUUID(), UUID.randomUUID(), "Kamal", Instant.now())));
        verifyNoInteractions(parcels);
    }

    @Test
    @DisplayName("Missing parcel triggers RetryableEventException")
    void retriesWhenParcelMissing() {
        UUID eventId = UUID.randomUUID();
        UUID parcelId = UUID.randomUUID();
        when(processedEvents.firstTime(eventId)).thenReturn(true);
        when(parcels.findById(parcelId)).thenReturn(Optional.empty());

        assertThatThrownBy(() -> handler.handle(new EventEnvelope<>(eventId, EventTypes.DELIVERY_ASSIGNED, 1,
                Instant.now(), UUID.randomUUID(),
                new DeliveryAssignedData(parcelId, UUID.randomUUID(), "Kamal", Instant.now()))))
                .isInstanceOf(RetryableEventException.class);
    }
}
