package com.swiftdrop.auth.merchant.dto;

import jakarta.validation.constraints.NotNull;

/** Admin request to toggle opt-in merchant order approval. */
public record OrderApprovalSettingRequest(@NotNull Boolean requiresOrderApproval) {
}
