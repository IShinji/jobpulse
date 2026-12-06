package dev.jobpulse.subscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

class ApiIT extends IntegrationTestBase {

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    String register(String email) throws Exception {
        String body = mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + email + "\",\"password\":\"correct-horse-1\"}"))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        return json.readTree(body).get("token").asText();
    }

    static String unique() {
        return "u" + UUID.randomUUID().toString().substring(0, 8) + "@example.org";
    }

    @Test
    void registerLoginAndRejectBadPassword() throws Exception {
        String email = unique();
        register(email);
        mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + email + "\",\"password\":\"correct-horse-1\"}"))
                .andExpect(status().isConflict());
        mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + email + "\",\"password\":\"correct-horse-1\"}"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.token").isNotEmpty());
        mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + email + "\",\"password\":\"wrong-password\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void subscriptionsRequireJwt() throws Exception {
        mvc.perform(get("/api/subscriptions")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/subscriptions").header("Authorization", "Bearer not-a-jwt"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void subscriptionCrudIsScopedToOwner() throws Exception {
        String alice = register(unique());
        String bob = register(unique());

        String created = mvc.perform(post("/api/subscriptions").header("Authorization", "Bearer " + alice)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"keywords\":[\"rust\"],\"cities\":[\"Seattle\"],\"channel\":\"WEBHOOK\",\"target\":\"https://hooks.example.org/a\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.active").value(true))
                .andReturn().getResponse().getContentAsString();
        JsonNode node = json.readTree(created);
        String id = node.get("subscriptionId").asText();

        mvc.perform(get("/api/subscriptions").header("Authorization", "Bearer " + alice))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1));
        mvc.perform(get("/api/subscriptions").header("Authorization", "Bearer " + bob))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(get("/api/subscriptions/" + id).header("Authorization", "Bearer " + bob))
                .andExpect(status().isNotFound());

        mvc.perform(put("/api/subscriptions/" + id).header("Authorization", "Bearer " + alice)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"keywords\":[\"java\"],\"channel\":\"EMAIL\",\"target\":\"a@example.org\",\"active\":false}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.keywords[0]").value("java"))
                .andExpect(jsonPath("$.active").value(false));

        mvc.perform(delete("/api/subscriptions/" + id).header("Authorization", "Bearer " + bob))
                .andExpect(status().isNotFound());
        mvc.perform(delete("/api/subscriptions/" + id).header("Authorization", "Bearer " + alice))
                .andExpect(status().isNoContent());
        mvc.perform(get("/api/subscriptions/" + id).header("Authorization", "Bearer " + alice))
                .andExpect(status().isNotFound());
    }

    @Test
    void invalidSubscriptionIsRejected() throws Exception {
        String t = register(unique());
        mvc.perform(post("/api/subscriptions").header("Authorization", "Bearer " + t)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"keywords\":[\"x\"]}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void openApiDocumentListsEndpoints() throws Exception {
        String doc = mvc.perform(get("/v3/api-docs")).andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        assertThat(doc).contains("/api/subscriptions", "/api/auth/login", "bearer");
    }
}
