package dev.jobpulse.subscription.privacy;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/** 本人简历与本人的访问审计；路径固定为 /api/me，只能操作 JWT 主体自己的数据。 */
@RestController
@RequestMapping("/api/me")
@Tag(name = "privacy", description = "简历（脱敏 + 加密）与访问审计")
public class ResumeController {

    public record ResumeRequest(@NotNull @Size(max = 50_000) String text) {}

    public record ResumeResponse(String text, Instant updatedAt) {}

    private final ResumeRepository resumes;
    private final AccessAuditService audit;

    public ResumeController(ResumeRepository resumes, AccessAuditService audit) {
        this.resumes = resumes;
        this.audit = audit;
    }

    static UUID me(Jwt jwt) {
        return UUID.fromString(jwt.getSubject());
    }

    @PutMapping("/resume")
    @Transactional
    @Operation(summary = "上传/粘贴简历；邮箱、电话、地址在落库前脱敏")
    public ResumeResponse put(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody ResumeRequest r) {
        UUID uid = me(jwt);
        Resume res = resumes.findById(uid).orElseGet(() -> new Resume(uid));
        res.setContent(PiiRedactor.redact(r.text()));
        resumes.save(res);
        audit.record(uid, uid, "WRITE", "resume");
        return new ResumeResponse(res.getContent(), res.getUpdatedAt());
    }

    @GetMapping("/resume")
    @Transactional
    @Operation(summary = "读取本人简历（已脱敏）；每次读取写审计")
    public ResumeResponse get(@AuthenticationPrincipal Jwt jwt) {
        UUID uid = me(jwt);
        Resume res = resumes.findById(uid)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "no resume"));
        audit.record(uid, uid, "READ", "resume");
        return new ResumeResponse(res.getContent(), res.getUpdatedAt());
    }

    @GetMapping("/audit")
    @Operation(summary = "谁在何时访问了我的敏感数据（最近 500 条，新到旧）")
    public List<AccessAuditService.AuditEntry> audit(@AuthenticationPrincipal Jwt jwt) {
        return audit.forSubject(me(jwt));
    }
}
