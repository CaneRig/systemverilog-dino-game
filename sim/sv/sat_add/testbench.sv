module test_add_saturation;

    // Test parameters
    parameter WIDTH = 8;
    parameter MIN_VALUE = 0;
    parameter MAX_VALUE = 104;
    
    // Test signals
    reg [WIDTH-1:0] a, b;
    wire [WIDTH-1:0] sum;
    integer test_count = 0;
    integer pass_count = 0;
    integer fail_count = 0;
    
    // Instantiate the DUT
    add_saturation #(
        .WIDTH(WIDTH),
        .MIN_VALUE(MIN_VALUE),
        .MAX_VALUE(MAX_VALUE)
    ) dut (
        .i_a(a),
        .i_b(b),
        .o_sum(sum)
    );
    
    // Task to test one addition case
    task test_case;
        input [WIDTH-1:0] a_val;
        input [WIDTH-1:0] b_val;
        input [WIDTH-1:0] expected_sum;
        string test_name;
        
        begin
            test_count = test_count + 1;
            
            // Apply inputs
            a = a_val;
            b = b_val;
            
            // Wait for signals to propagate
            #1;
            
            // Check result
            if (sum === expected_sum) begin
                $display("TEST %0d PASSED: %0d + %0d = %0d (expected %0d)", 
                         test_count, a_val, b_val, sum, expected_sum);
                pass_count = pass_count + 1;
            end else begin
                $display("TEST %0d FAILED: %0d + %0d = %0d, expected %0d", 
                         test_count, a_val, b_val, sum, expected_sum);
                fail_count = fail_count + 1;
            end
        end
    endtask
    
    // Test suite
    initial begin
        $display("\n=== Starting add_saturation Testbench ===");
        $display("Width: %0d, Min: %0d, Max: %0d", WIDTH, MIN_VALUE, MAX_VALUE);
        
        // Test 1: Normal addition (no saturation)
        test_case(10, 20, 30);
        test_case(50, 25, 75);
        test_case(100, 100, MAX_VALUE);
        
        // Test 2: Edge cases near maximum
        test_case(200, 50, MAX_VALUE);      // Below max
        test_case(200, 55, MAX_VALUE);      // At max
        test_case(200, 60, MAX_VALUE);      // Above max -> saturate
        
        // Test 3: Overflow cases
        test_case(255, 0, MAX_VALUE);       // Max + 0
        test_case(255, 1, MAX_VALUE);       // Overflow -> saturate
        test_case(255, 255, MAX_VALUE);     // Double overflow
        
        // Test 4: Random tests
        repeat (10) begin
            reg [WIDTH-1:0] rand_a, rand_b;
            reg [WIDTH:0] expected;  // Need extra bit for calculation
            
            rand_a = $random % (MAX_VALUE + 1);
            rand_b = $random % (MAX_VALUE + 1);
            expected = rand_a + rand_b;
            
            // Apply saturation in testbench
            if (expected > MAX_VALUE) begin
                expected = MAX_VALUE;
            end else if (expected < MIN_VALUE) begin
                expected = MIN_VALUE;
            end
            
            test_case(rand_a, rand_b, expected[WIDTH-1:0]);
        end
        
        // Test 5: Corner cases
        test_case(0, 0, 0);           // Zero + Zero
        test_case(0, 1, 1);           // Min + 1
        test_case(1, 0, 1);           // 1 + Min
        test_case(MAX_VALUE-1, 1, MAX_VALUE);       // Just below max
        test_case(MAX_VALUE, 0, MAX_VALUE);       // Max + 0
        
        // Summary
        $display("\n=== Test Summary ===");
        $display("Total tests: %0d", test_count);
        $display("Passed: %0d", pass_count);
        $display("Failed: %0d", fail_count);
        $display("Pass rate: %.1f%%", (pass_count * 100.0) / test_count);
        
        if (fail_count == 0) begin
            $display("\nAll tests PASSED!");
        end else begin
            $display("\nSome tests FAILED!");
        end
        
        $finish;
    end
    
endmodule