package dev.jobpulse.subscription.api;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.time.Instant;
import java.util.List;
import java.util.Objects;
import java.util.UUID;
import jobpulse.v1.SubscriptionOuterClass.NotificationChannel;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/subscriptions")
@Tag(name = "subscriptions", description = "订阅规则 CRUD（只能操作自己的订阅）")
@SecurityRequirement(name = "bearer")
public class SubscriptionController {

    public enum Channel {
        EMAIL(NotificationChannel.NOTIFICATION_CHANNEL_EMAIL), WEBHOOK(NotificationChannel.NOTIFICATION_CHANNEL_WEBHOOK);

        final NotificationChannel proto;

        Channel(NotificationChannel proto) { this.proto = proto; }

        static Channel of(short v) {
            for (Channel c : values()) if (c.proto.getNumber() == v) return c;
            throw new IllegalArgumentException("unknown channel " + v);
        }
    }

    /** 字段之间 AND、列表内 OR、空列表 = 不限；active 缺省为 true。 */
    public record SubscriptionRequest(
            @Size(max = 50) List<@NotBlank String> sources,
            @Size(max = 50) List<@NotBlank String> keywords,
            @Size(max = 50) List<@NotBlank String> cities,
            @Size(max = 50) List<@NotBlank String> categories,
            @NotNull Channel channel,
            @NotBlank @Size(max = 2048) String target,
            Boolean active) {}

    public record SubscriptionResponse(UUID subscriptionId, List<String> sources, List<String> keywords,
                                       List<String> cities, List<String> categories, Channel channel,
                                       String target, boolean active, Instant createdAt) {
        static SubscriptionResponse of(Subscription s) {
            return new SubscriptionResponse(s.getId(), s.getSources(), s.getKeywords(), s.getCities(),
                    s.getCategories(), Channel.of(s.getChannel()), s.getTarget(), s.isActive(), s.getCreatedAt());
        }
    }

    private final SubscriptionRepository repo;

    public SubscriptionController(SubscriptionRepository repo) {
        this.repo = repo;
    }

    static UUID userId(Jwt jwt) {
        return UUID.fromString(jwt.getSubject());
    }

    private static List<String> orEmpty(List<String> xs) {
        return xs == null ? List.of() : xs.stream().map(String::trim).toList();
    }

    private Subscription own(Jwt jwt, UUID id) {
        return repo.findByIdAndUserId(id, userId(jwt))
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "subscription not found"));
    }

    private static void apply(Subscription s, SubscriptionRequest r) {
        s.apply(orEmpty(r.sources()), orEmpty(r.keywords()), orEmpty(r.cities()), orEmpty(r.categories()),
                (short) r.channel().proto.getNumber(), r.target().trim(), Objects.requireNonNullElse(r.active(), true));
    }

    @GetMapping
    @Operation(summary = "列出我的订阅")
    public List<SubscriptionResponse> list(@AuthenticationPrincipal Jwt jwt) {
        return repo.findByUserIdOrderByCreatedAt(userId(jwt)).stream().map(SubscriptionResponse::of).toList();
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    @Operation(summary = "创建订阅")
    public SubscriptionResponse create(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody SubscriptionRequest r) {
        Subscription s = new Subscription(userId(jwt));
        apply(s, r);
        return SubscriptionResponse.of(repo.save(s));
    }

    @GetMapping("/{id}")
    @Operation(summary = "查看订阅；不是自己的返回 404")
    public SubscriptionResponse get(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return SubscriptionResponse.of(own(jwt, id));
    }

    @PutMapping("/{id}")
    @Transactional
    @Operation(summary = "整体替换订阅规则")
    public SubscriptionResponse update(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                                       @Valid @RequestBody SubscriptionRequest r) {
        Subscription s = own(jwt, id);
        apply(s, r);
        return SubscriptionResponse.of(repo.saveAndFlush(s));
    }

    @DeleteMapping("/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    @Transactional
    @Operation(summary = "删除订阅")
    public void delete(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        repo.delete(own(jwt, id));
    }
}
