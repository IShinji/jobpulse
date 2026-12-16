using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.ChangeTracking;
using Microsoft.EntityFrameworkCore.Storage.ValueConversion;

namespace JobPulse.Subscription.Core;

[JsonSerializable(typeof(string[]))]
internal sealed partial class StringListJsonContext : JsonSerializerContext;

/// <summary>SQL Server 没有数组类型：字符串列表以 JSON 数组存进 nvarchar(max)（用源生成的序列化器，不走反射）。</summary>
public sealed class SubscriptionDbContext : DbContext
{
    private static readonly ValueConverter<IReadOnlyList<string>, string> ListConverter = new(
        v => JsonSerializer.Serialize(v.ToArray(), StringListJsonContext.Default.StringArray),
        v => JsonSerializer.Deserialize(v, StringListJsonContext.Default.StringArray) ?? Array.Empty<string>());

    private static readonly ValueComparer<IReadOnlyList<string>> ListComparer = new(
        (a, b) => a != null && b != null && a.SequenceEqual(b),
        v => v.Aggregate(0, (h, s) => HashCode.Combine(h, s)),
        v => v.ToArray());

    public SubscriptionDbContext(DbContextOptions<SubscriptionDbContext> options)
        : base(options)
    {
    }

    public DbSet<User> Users => Set<User>();

    public DbSet<SubscriptionEntity> Subscriptions => Set<SubscriptionEntity>();

    public DbSet<NotificationRecord> Notifications => Set<NotificationRecord>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        ArgumentNullException.ThrowIfNull(modelBuilder);

        modelBuilder.Entity<User>(e =>
        {
            e.ToTable("users");
            e.HasKey(x => x.Id);
            e.Property(x => x.Email).HasMaxLength(320).IsRequired();
            e.HasIndex(x => x.Email).IsUnique();
            e.Property(x => x.PasswordHash).IsRequired();
        });

        modelBuilder.Entity<SubscriptionEntity>(e =>
        {
            e.ToTable("subscriptions");
            e.HasKey(x => x.Id);
            foreach (var name in new[] { nameof(SubscriptionEntity.Sources), nameof(SubscriptionEntity.Keywords), nameof(SubscriptionEntity.Cities), nameof(SubscriptionEntity.Categories) })
            {
                e.Property(name).HasConversion(ListConverter, ListComparer).HasColumnType("nvarchar(max)").IsRequired();
            }

            e.Property(x => x.Target).HasMaxLength(2048).IsRequired();
            e.HasIndex(x => x.UserId);
            e.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
        });

        modelBuilder.Entity<NotificationRecord>(e =>
        {
            e.ToTable("notifications");
            e.HasKey(x => x.Id);
            e.Property(x => x.EventId).HasMaxLength(200).IsRequired();
            e.Property(x => x.JobKey).HasMaxLength(500).IsRequired();
            e.HasIndex(x => new { x.SubscriptionId, x.EventId }).IsUnique();
            e.HasIndex(x => new { x.UserId, x.CreatedAt });
            // 通知随订阅级联删除；notifications.user_id 不设外键（与 migrations/0003_subscription.sql 一致）。
            e.HasOne<SubscriptionEntity>().WithMany().HasForeignKey(x => x.SubscriptionId).OnDelete(DeleteBehavior.Cascade);
        });
    }
}
