package dev.jobpulse.subscription.auth;

import dev.jobpulse.subscription.config.JobpulseProperties;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.time.Duration;
import java.time.Instant;
import java.util.Locale;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.oauth2.jose.jws.MacAlgorithm;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/auth")
@Tag(name = "auth", description = "注册与登录，返回 JWT")
public class AuthController {

    public record Credentials(@NotBlank @Email String email, @NotBlank @Size(min = 8, max = 128) String password) {}

    public record TokenResponse(String userId, String token, Instant expiresAt) {}

    private final UserRepository users;
    private final PasswordEncoder encoder;
    private final JwtEncoder jwt;
    private final Duration ttl;

    public AuthController(UserRepository users, PasswordEncoder encoder, JwtEncoder jwt, JobpulseProperties props) {
        this.users = users;
        this.encoder = encoder;
        this.jwt = jwt;
        this.ttl = Duration.ofMinutes(props.jwt().ttlMinutes());
    }

    @PostMapping("/register")
    @ResponseStatus(HttpStatus.CREATED)
    @Operation(summary = "注册；邮箱已存在返回 409")
    public TokenResponse register(@Valid @RequestBody Credentials c) {
        String email = c.email().trim().toLowerCase(Locale.ROOT);
        if (users.findByEmail(email).isPresent()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "email already registered");
        }
        User u;
        try {
            u = users.saveAndFlush(new User(email, encoder.encode(c.password())));
        } catch (DataIntegrityViolationException e) { // 并发注册同一邮箱
            throw new ResponseStatusException(HttpStatus.CONFLICT, "email already registered");
        }
        return issue(u);
    }

    @PostMapping("/login")
    @Operation(summary = "登录；密码错误返回 401")
    public TokenResponse login(@Valid @RequestBody Credentials c) {
        User u = users.findByEmail(c.email().trim().toLowerCase(Locale.ROOT))
                .filter(x -> encoder.matches(c.password(), x.getPasswordHash()))
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "bad credentials"));
        return issue(u);
    }

    private TokenResponse issue(User u) {
        Instant now = Instant.now();
        Instant exp = now.plus(ttl);
        JwtClaimsSet claims = JwtClaimsSet.builder().issuer("jobpulse-subscription").subject(u.getId().toString())
                .issuedAt(now).expiresAt(exp).claim("email", u.getEmail()).build();
        String token = jwt.encode(JwtEncoderParameters.from(JwsHeader.with(MacAlgorithm.HS256).build(), claims)).getTokenValue();
        return new TokenResponse(u.getId().toString(), token, exp);
    }
}
