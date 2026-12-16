using System.Text;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;

namespace JobPulse.Subscription.Api;

internal sealed class TokenService
{
    private const string Issuer = "jobpulse-subscription";
    private readonly SymmetricSecurityKey _key;
    private readonly TimeSpan _ttl;

    public TokenService(IConfiguration configuration)
    {
        _key = KeyFrom(configuration);
        _ttl = TimeSpan.FromMinutes(configuration.GetValue("JWT_TTL_MINUTES", 60));
    }

    public static SymmetricSecurityKey KeyFrom(IConfiguration configuration)
    {
        var secret = configuration["JWT_SECRET"];
        if (secret is null || Encoding.UTF8.GetByteCount(secret) < 32)
        {
            throw new InvalidOperationException("JWT_SECRET 必须设置且不少于 32 字节");
        }

        return new SymmetricSecurityKey(Encoding.UTF8.GetBytes(secret));
    }

    public static string IssuerName => Issuer;

    public (string Token, DateTimeOffset ExpiresAt) Issue(Guid userId, string email)
    {
        var now = DateTimeOffset.UtcNow;
        var expires = now + _ttl;
        var descriptor = new SecurityTokenDescriptor
        {
            Issuer = Issuer,
            Subject = new System.Security.Claims.ClaimsIdentity(
            [
                new System.Security.Claims.Claim(JwtRegisteredClaimNames.Sub, userId.ToString()),
                new System.Security.Claims.Claim(JwtRegisteredClaimNames.Email, email),
            ]),
            IssuedAt = now.UtcDateTime,
            Expires = expires.UtcDateTime,
            SigningCredentials = new SigningCredentials(_key, SecurityAlgorithms.HmacSha256),
        };
        return (new JsonWebTokenHandler().CreateToken(descriptor), expires);
    }
}
