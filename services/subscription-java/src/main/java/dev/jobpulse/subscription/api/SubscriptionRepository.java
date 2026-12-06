package dev.jobpulse.subscription.api;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface SubscriptionRepository extends JpaRepository<Subscription, UUID> {
    List<Subscription> findByUserIdOrderByCreatedAt(UUID userId);

    Optional<Subscription> findByIdAndUserId(UUID id, UUID userId);
}
