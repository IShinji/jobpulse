package dev.jobpulse.subscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.slf4j.LoggerFactory;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;

@ExtendWith(OutputCaptureExtension.class)
class ResumePrivacyIT extends IntegrationTestBase {

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate jdbc;

    JsonNode register() throws Exception {
        String email = "u" + UUID.randomUUID().toString().substring(0, 8) + "@example.org";
        String body = mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + email + "\",\"password\":\"correct-horse-1\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        return json.readTree(body);
    }

    @Test
    void resumeIsRedactedEncryptedAndAudited() throws Exception {
        JsonNode alice = register();
        String token = "Bearer " + alice.get("token").asText();
        UUID uid = UUID.fromString(alice.get("userId").asText());
        String text = "Alice 邮箱 alice@example.org 手机 13812345678 地址：上海市浦东新区世纪大道100号 技能 Kafka";

        mvc.perform(put("/api/me/resume").header("Authorization", token).contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(Map.of("text", text))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.text").value(org.hamcrest.Matchers.not(org.hamcrest.Matchers.containsString("13812345678"))));

        String stored = jdbc.queryForObject("SELECT content_enc FROM resumes WHERE user_id = ?", String.class, uid);
        assertThat(stored).startsWith("v1:").doesNotContain("Kafka", "alice@", "13812345678");

        mvc.perform(get("/api/me/resume").header("Authorization", token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.text").value(org.hamcrest.Matchers.containsString("技能 Kafka")))
                .andExpect(jsonPath("$.text").value(org.hamcrest.Matchers.containsString("[EMAIL]")));

        String audit = mvc.perform(get("/api/me/audit").header("Authorization", token))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        JsonNode rows = json.readTree(audit);
        assertThat(rows).hasSize(2);
        assertThat(rows.get(0).get("action").asText()).isEqualTo("READ");
        assertThat(rows.get(1).get("action").asText()).isEqualTo("WRITE");
        assertThat(rows.get(0).get("actorId").asText()).isEqualTo(uid.toString());
        assertThat(rows.get(0).get("resource").asText()).isEqualTo("resume");
    }

    @Test
    void auditIsOwnOnlyAndAppendOnly() throws Exception {
        JsonNode alice = register();
        JsonNode bob = register();
        mvc.perform(put("/api/me/resume").header("Authorization", "Bearer " + alice.get("token").asText())
                        .contentType(MediaType.APPLICATION_JSON).content("{\"text\":\"Rust 5 years\"}"))
                .andExpect(status().isOk());
        mvc.perform(get("/api/me/audit").header("Authorization", "Bearer " + bob.get("token").asText()))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(get("/api/me/resume").header("Authorization", "Bearer " + bob.get("token").asText()))
                .andExpect(status().isNotFound());
        mvc.perform(get("/api/me/audit")).andExpect(status().isUnauthorized());

        UUID aid = UUID.fromString(alice.get("userId").asText());
        assertThatThrownBy(() -> jdbc.update("UPDATE access_audit SET action = 'X' WHERE subject_user_id = ?", aid))
                .hasMessageContaining("append-only");
        assertThatThrownBy(() -> jdbc.update("DELETE FROM access_audit WHERE subject_user_id = ?", aid))
                .hasMessageContaining("append-only");
        List<String> acts = jdbc.queryForList("SELECT action FROM access_audit WHERE subject_user_id = ?", String.class, aid);
        assertThat(acts).containsExactly("WRITE");
    }

    @Test
    void applicationLogsAreMasked(CapturedOutput out) {
        LoggerFactory.getLogger("privacy-test").info("user carol@example.org phone 13987654321 tel (206) 555-0142");
        assertThat(out.getOut()).contains("user [EMAIL] phone [PHONE] tel [PHONE]")
                .doesNotContain("carol@example.org", "13987654321");
    }
}
