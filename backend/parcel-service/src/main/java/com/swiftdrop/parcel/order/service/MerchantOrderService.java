package com.swiftdrop.parcel.order.service;

import com.swiftdrop.common.enums.OwnerType;
import com.swiftdrop.common.enums.ParcelStatus;
import com.swiftdrop.common.security.CurrentUsers;
import com.swiftdrop.parcel.create.dto.CreationRequest;
import com.swiftdrop.parcel.create.dto.CreationResult;
import com.swiftdrop.parcel.create.dto.ParcelDetailDto;
import com.swiftdrop.parcel.create.mapper.ParcelDetailMapper;
import com.swiftdrop.parcel.create.service.IdempotencyService;
import com.swiftdrop.parcel.create.service.ParcelCreationService;
import com.swiftdrop.parcel.lifecycle.service.ParcelTransitionService;
import com.swiftdrop.parcel.order.dto.MerchantOrderCancellationResponse;
import com.swiftdrop.parcel.order.dto.MerchantOrderCreatedResponse;
import com.swiftdrop.parcel.order.dto.MerchantOrderCreationRequest;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/**
 * FR-PAR-007 through the one shared creation path (FR-PAR-006, master 8.1). Its order is Flow 4.3: idempotency
 * lookup first, then the merchant re-check (BR-23) through the discount resolver, pricing with the merchant discount,
 * the optional expectedFee comparison, and one transaction that also enforces merchantReference uniqueness (BR-22).
 */
@Service
public class MerchantOrderService {

    private final ParcelCreationService creation;
    private final IdempotencyService idempotency;
    private final MerchantEligibility eligibility;
    private final ParcelTransitionService transitions;
    private final ParcelDetailMapper mapper;
    private final String publicBaseUrl;

    public MerchantOrderService(ParcelCreationService creation, IdempotencyService idempotency,
                                MerchantEligibility eligibility, ParcelTransitionService transitions,
                                ParcelDetailMapper mapper,
                                @Value("${parcel.public-base-url}") String publicBaseUrl) {
        this.creation = creation;
        this.idempotency = idempotency;
        this.eligibility = eligibility;
        this.transitions = transitions;
        this.mapper = mapper;
        this.publicBaseUrl = publicBaseUrl;
    }

    /**
     * FR-PAR-008, BR-07, BR-23: the merchant is re-checked in auth-service, then the one lifecycle service cancels
     * the order while CREATED or PENDING_CONFIRMATION.
     */
    public MerchantOrderCancellationResponse cancel(UUID merchantId, UUID orderId, String reason) {
        eligibility.requireActive(merchantId);
        return MerchantOrderCancellationResponse.from(transitions.cancelAsOwner(orderId, CurrentUsers.get(), reason));
    }

    /** Phase 5: Idempotently approves a PENDING_CONFIRMATION merchant order and creates its delivery. */
    public ParcelDetailDto approve(UUID merchantId, UUID orderId) {
        eligibility.requireActive(merchantId);
        return mapper.toDetail(transitions.approvePendingOrder(orderId, CurrentUsers.get()));
    }

    public CreationResult create(UUID merchantId, MerchantOrderCreationRequest body, String idempotencyKey) {
        AtomicBoolean requiresOrderApproval = new AtomicBoolean(false);
        return creation.create(new CreationRequest(OwnerType.MERCHANT, merchantId, body.toParcelInput(),
                body.expectedFee(), body.merchantReference(), idempotencyKey, idempotency.hashRequest(body),
                () -> {
                    var active = eligibility.requireActiveMerchant(merchantId);
                    requiresOrderApproval.set(active.requiresOrderApproval());
                    return active.discountPercent();
                },
                created -> MerchantOrderCreatedResponse.from(created, publicBaseUrl),
                () -> requiresOrderApproval.get() ? ParcelStatus.PENDING_CONFIRMATION : ParcelStatus.CREATED));
    }
}
